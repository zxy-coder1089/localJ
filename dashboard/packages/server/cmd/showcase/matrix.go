package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"os/exec"
	"strconv"
	"time"

	"github.com/gin-gonic/gin"
)

const matrixBatch = "stab10_all_v2"
const matrixEndpoint = "/api/v1/eval/behavior"
const matrixQIDs = "/api/v1/eval/qids"

type matrixAPI struct {
	allowed map[int]bool
	call    func(context.Context, string, int) ([]byte, error)
	slots   chan struct{}
}

// Neither a model name nor source code, paths, or shell arguments come from the browser.
func matrices(a archive, script string) (*matrixAPI, error) {
	if script == "" {
		return nil, nil
	}
	var batch struct{ Data []int }
	if err := json.Unmarshal(a.Data[matrixQIDs+"?batch="+matrixBatch], &batch); err != nil {
		return nil, err
	}
	m := &matrixAPI{allowed: map[int]bool{}, slots: make(chan struct{}, 3)}
	for _, q := range batch.Data {
		if q <= 0 || m.allowed[q] {
			return nil, fmt.Errorf("invalid stability qid")
		}
		m.allowed[q] = true
	}
	m.call = func(ctx context.Context, op string, q int) ([]byte, error) {
		cmd := exec.CommandContext(ctx, "/usr/bin/python3", "-IB", script)
		input, _ := json.Marshal(gin.H{"op": op, "qid": q})
		cmd.Stdin = bytes.NewReader(input)
		return cmd.Output()
	}
	return m, nil
}

func (m *matrixAPI) serve(c *gin.Context) {
	if c.Query("batch") != matrixBatch {
		c.AbortWithStatus(403)
		return
	}
	op := "list"
	q := 0
	if c.Request.URL.Path == matrixEndpoint {
		var err error
		q, err = strconv.Atoi(c.Query("qid"))
		if err != nil || !m.allowed[q] {
			c.AbortWithStatusJSON(400, gin.H{"error": "题号不属于该批次"})
			return
		}
		op = "read"
		if c.Request.Method == "POST" {
			if c.GetHeader("X-Matrix-Request") != "1" {
				c.AbortWithStatus(403)
				return
			}
			op = "compute"
			if c.Query("force") == "1" {
				op = "replay"
			}
		} else if c.Query("force") == "1" {
			c.AbortWithStatus(403)
			return
		}
	}
	select {
	case m.slots <- struct{}{}:
		defer func() { <-m.slots }()
	default:
		c.AbortWithStatusJSON(429, gin.H{"error": "矩阵查询繁忙，请稍后重试"})
		return
	}
	ctx, cancel := context.WithTimeout(c.Request.Context(), 12*time.Second)
	defer cancel()
	raw, err := m.call(ctx, op, q)
	var info struct{ Error string }
	if err != nil || json.Unmarshal(raw, &info) != nil {
		c.AbortWithStatusJSON(503, gin.H{"error": "暂时无法连接矩阵服务，请稍后刷新"})
		return
	}
	status := http.StatusOK
	if info.Error != "" {
		status = http.StatusConflict
	}
	c.Data(status, "application/json; charset=utf-8", raw)
}
