package handler

import (
	"encoding/json"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/gin-gonic/gin"
)

// 批量评测：前端选模型 -> 后台跑 local.tools.run_batch -> 结果写独立批次库。
// 状态走文件（local/results/batches/<batch>.status.json），前端轮询即可，
// 这样重启服务不会丢进度。

type evalStartRequest struct {
	Models       []string `json:"models"`
	Languages    []string `json:"languages"`
	SkipGenerate bool     `json:"skip_generate"`
	Workers      int      `json:"workers"`
}

// repoRoot 解析仓库根目录（服务默认在 packages/server 下运行）。
func (h *Handler) repoRoot() string {
	candidates := []string{}
	if h.cfg != nil && h.cfg.Lab.WorkspaceRoot != "" {
		candidates = append(candidates, h.cfg.Lab.WorkspaceRoot)
	}
	candidates = append(candidates, "../../../..", "../..", "..", ".")
	for _, c := range candidates {
		abs, err := filepath.Abs(c)
		if err != nil {
			continue
		}
		if _, err := os.Stat(filepath.Join(abs, "local", "tools", "run_batch.py")); err == nil {
			return abs
		}
	}
	return ""
}

func (h *Handler) batchesDir() string {
	root := h.repoRoot()
	if root == "" {
		return ""
	}
	return filepath.Join(root, "local", "results", "batches")
}

// StartEval 启动一次批量评测。
func (h *Handler) StartEval(c *gin.Context) {
	var req evalStartRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "请求体不是合法 JSON"})
		return
	}
	models := []string{}
	for _, m := range req.Models {
		if s := strings.TrimSpace(m); s != "" {
			models = append(models, s)
		}
	}
	if len(models) == 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "至少选择一个模型"})
		return
	}
	root := h.repoRoot()
	if root == "" {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "找不到仓库根目录"})
		return
	}
	batch := "eval_" + time.Now().Format("20060102_150405")
	args := []string{"-u", "-B", "-X", "utf8", "-m", "local.tools.run_batch",
		"--batch", batch, "--models", strings.Join(models, ",")}
	if len(req.Languages) > 0 {
		args = append(args, "--languages", strings.Join(req.Languages, ","))
	}
	if req.SkipGenerate {
		args = append(args, "--skip-generate")
	}
	if req.Workers > 0 {
		args = append(args, "--workers", itoa(req.Workers))
	}
	python := "python"
	if h.cfg != nil && h.cfg.Lab.PythonPath != "" {
		python = h.cfg.Lab.PythonPath
	}
	cmd := exec.Command(python, args...)
	cmd.Dir = root
	logPath := filepath.Join(h.batchesDir(), batch+".log")
	_ = os.MkdirAll(h.batchesDir(), 0o755)
	logFile, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "无法写日志: " + err.Error()})
		return
	}
	cmd.Stdout = logFile
	cmd.Stderr = logFile
	if err := cmd.Start(); err != nil {
		logFile.Close()
		c.JSON(http.StatusInternalServerError, gin.H{"error": "启动失败: " + err.Error()})
		return
	}
	go func() { _ = cmd.Wait(); logFile.Close() }()

	c.JSON(http.StatusOK, gin.H{"batch": batch, "models": models, "log": logPath})
}

// GetEvalStatus 返回某批次的状态文件内容。
func (h *Handler) GetEvalStatus(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次名无效"})
		return
	}
	path := filepath.Join(h.batchesDir(), batch+".status.json")
	data, err := os.ReadFile(path)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "批次不存在或尚未开始"})
		return
	}
	var payload any
	if err := json.Unmarshal(data, &payload); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "状态文件损坏"})
		return
	}
	c.JSON(http.StatusOK, payload)
}

// ListEvalBatches 列出所有批次（状态摘要 + 对应库文件）。
func (h *Handler) ListEvalBatches(c *gin.Context) {
	dir := h.batchesDir()
	type item struct {
		Batch    string          `json:"batch"`
		State    string          `json:"state"`
		Stage    string          `json:"stage"`
		Models   []string        `json:"models"`
		Database string          `json:"database"`
		Updated  string          `json:"updated_at"`
		Raw      json.RawMessage `json:"-"`
	}
	out := []item{}
	entries, err := os.ReadDir(dir)
	if err == nil {
		for _, e := range entries {
			if e.IsDir() || !strings.HasSuffix(e.Name(), ".status.json") {
				continue
			}
			batch := strings.TrimSuffix(e.Name(), ".status.json")
			data, err := os.ReadFile(filepath.Join(dir, e.Name()))
			if err != nil {
				continue
			}
			var v struct {
				State    string                     `json:"state"`
				Stage    string                     `json:"stage"`
				Updated  string                     `json:"updated_at"`
				Database string                     `json:"database"`
				Models   map[string]json.RawMessage `json:"models"`
			}
			if json.Unmarshal(data, &v) != nil {
				continue
			}
			names := make([]string, 0, len(v.Models))
			for name := range v.Models {
				names = append(names, name)
			}
			sort.Strings(names)
			// 进程被杀/机器重启时状态文件会停在 running；超过 10 分钟没更新就标成中断，
			// 否则前端会一直显示"评测进行中"。
			if v.State == "running" || v.State == "pending" {
				if info, err := e.Info(); err == nil && time.Since(info.ModTime()) > 10*time.Minute {
					v.State = "interrupted"
					v.Stage = v.Stage + "（进程已退出）"
				}
			}
			out = append(out, item{Batch: batch, State: v.State, Stage: v.Stage,
				Models: names, Database: v.Database, Updated: v.Updated})
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Updated > out[j].Updated })
	c.JSON(http.StatusOK, gin.H{"data": out})
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	neg := n < 0
	if neg {
		n = -n
	}
	var b []byte
	for n > 0 {
		b = append([]byte{byte('0' + n%10)}, b...)
		n /= 10
	}
	if neg {
		return "-" + string(b)
	}
	return string(b)
}
