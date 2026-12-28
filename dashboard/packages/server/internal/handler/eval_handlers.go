package handler

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/m1inato/mcibench-board/internal/model"
	"gorm.io/driver/sqlite"
	"gorm.io/gorm"
)

// 批量评测：前端选模型 -> 后台跑 local.tools.run_batch -> 结果写独立批次库。
// 状态走文件（local/results/batches/<batch>.status.json），前端轮询即可，
// 这样重启服务不会丢进度。

type evalStartRequest struct {
	Models       []string `json:"models"`
	Languages    []string `json:"languages"`
	Batch        string   `json:"batch"`
	SkipGenerate bool     `json:"skip_generate"`
	Workers      int      `json:"workers"`
	// Limit 只取题库前 N 题（0 或负数表示整库）。前端「题量」用它，
	// 否则想先跑一两题验证链路也只能跑满 500 题。
	Limit int `json:"limit"`
	// Samples 每个槽位生成几个候选（pass@k 的 k）。行为矩阵需要 ≥2。
	Samples int `json:"samples"`
	// Behavior 批次末尾为前 N 题预算行为矩阵（0=不预算）。
	Behavior int `json:"behavior"`
	// Qids 指定题号（逗号/空格分隔）。非空时优先于 Limit。
	Qids string `json:"qids"`
	// Task gen=代码生成；trans=代码翻译（此时 Languages 是目标语言，SrcLang 是源语言 key）
	Task string `json:"task"`
	// SrcLang 翻译的源语言 key（python3/rust/...），仅 task=trans 用；all=全语言对
	SrcLang string `json:"src_lang"`
	// SourceMode 翻译仅允许 verified_reference，空值使用同一默认规则
	SourceMode string `json:"source_mode"`
}

var batchNameRe = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)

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
	if name := strings.TrimSpace(req.Batch); name != "" {
		if !batchNameRe.MatchString(name) {
			c.JSON(http.StatusBadRequest, gin.H{"error": "批次名只能包含字母、数字、下划线和短横线，最长 64 字符"})
			return
		}
		if _, err := os.Stat(filepath.Join(h.batchesDir(), name+".status.json")); err == nil {
			c.JSON(http.StatusConflict, gin.H{"error": "批次名已存在，请换一个"})
			return
		}
		batch = name
	}
	task := strings.TrimSpace(req.Task)
	if task != "trans" {
		task = "gen"
	}
	srcLang := strings.TrimSpace(req.SrcLang)
	if task == "trans" {
		if srcLang == "" {
			c.JSON(http.StatusBadRequest, gin.H{"error": "代码翻译必须指定源语言"})
			return
		}
		if srcLang != "all" && len(req.Languages) == 0 {
			c.JSON(http.StatusBadRequest, gin.H{"error": "代码翻译至少选择一个目标语言"})
			return
		}
	}
	args := []string{"-u", "-B", "-X", "utf8", "-m", "local.tools.run_batch",
		"--batch", batch, "--models", strings.Join(models, ","), "--task", task}
	if task == "trans" {
		if mode := strings.TrimSpace(req.SourceMode); mode != "" && mode != "verified_reference" {
			c.JSON(http.StatusBadRequest, gin.H{"error": "翻译只支持共用已验证的参考源码，请刷新页面"})
			return
		}
		args = append(args, "--src-lang", srcLang, "--source-mode", "verified_reference")
	}
	if len(req.Languages) > 0 {
		langs := req.Languages
		if task == "trans" && srcLang != "all" {
			// 目标语言里去掉源语言本身（自翻译没有意义，run_batch 也会剔除，
			// 但这里先滤一遍，批次名/计数才准确）
			kept := make([]string, 0, len(langs))
			for _, l := range langs {
				if strings.TrimSpace(l) != srcLang {
					kept = append(kept, l)
				}
			}
			if len(kept) == 0 {
				c.JSON(http.StatusBadRequest, gin.H{"error": "目标语言不能只有源语言"})
				return
			}
			langs = kept
		}
		args = append(args, "--languages", strings.Join(langs, ","))
	}
	// 指定题号：直接写成本批的 qids 文件，优先于「题量」。
	if raw := strings.TrimSpace(req.Qids); raw != "" {
		fields := strings.FieldsFunc(raw, func(r rune) bool {
			return r == ',' || r == ' ' || r == '\t' || r == '\n' || r == '，'
		})
		qids := make([]string, 0, len(fields))
		for _, f := range fields {
			if f == "" {
				continue
			}
			n, err := strconv.Atoi(f)
			if err != nil || n <= 0 {
				c.JSON(http.StatusBadRequest, gin.H{"error": "题号只能是正整数：" + f})
				return
			}
			qids = append(qids, strconv.Itoa(n))
		}
		if len(qids) == 0 {
			c.JSON(http.StatusBadRequest, gin.H{"error": "题号列表为空"})
			return
		}
		qfile := filepath.Join(h.batchesDir(), batch+".qids.txt")
		if err := os.WriteFile(qfile, []byte(strings.Join(qids, ",")), 0o644); err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "写入题目清单失败: " + err.Error()})
			return
		}
		args = append(args, "--qids-file", qfile)
	} else if req.Limit > 0 {
		// 题量：从 local/eval_bank.txt 取前 N 题写成本批的 qids 文件。
		bank := filepath.Join(root, "local", "eval_bank.txt")
		raw, err := os.ReadFile(bank)
		if err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "读取题库失败: " + err.Error()})
			return
		}
		qids := make([]string, 0, req.Limit)
		for _, line := range strings.Split(string(raw), "\n") {
			s := strings.TrimSpace(line)
			if s == "" || strings.HasPrefix(s, "#") {
				continue
			}
			qids = append(qids, s)
			if len(qids) >= req.Limit {
				break
			}
		}
		if len(qids) == 0 {
			c.JSON(http.StatusBadRequest, gin.H{"error": "题库为空，无法确定题量"})
			return
		}
		qfile := filepath.Join(h.batchesDir(), batch+".qids.txt")
		if err := os.WriteFile(qfile, []byte(strings.Join(qids, ",")), 0o644); err != nil {
			c.JSON(http.StatusInternalServerError, gin.H{"error": "写入题目清单失败: " + err.Error()})
			return
		}
		args = append(args, "--qids-file", qfile)
	}
	if req.SkipGenerate {
		args = append(args, "--skip-generate")
	}
	if req.Workers > 0 {
		args = append(args, "--workers", itoa(req.Workers))
	}
	if req.Samples > 0 {
		args = append(args, "--samples", itoa(req.Samples))
	}
	// 行为相似矩阵在批次结束时就预算好，前端点题号直接读缓存，
	// 不再"点一下等几分钟"。
	if req.Behavior > 0 {
		args = append(args, "--behavior-problems", itoa(req.Behavior))
	} else {
		args = append(args, "--behavior-problems", "0")
	}
	if h.cfg != nil && h.cfg.Eval.APIKey != "" {
		args = append(args, "--key", h.cfg.Eval.APIKey)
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
		Batch      string          `json:"batch"`
		State      string          `json:"state"`
		Stage      string          `json:"stage"`
		Models     []string        `json:"models"`
		Database   string          `json:"database"`
		Updated    string          `json:"updated_at"`
		Failed     int             `json:"failed"`
		Task       string          `json:"task"`
		SourceMode string          `json:"source_mode,omitempty"`
		Raw        json.RawMessage `json:"-"`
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
				State      string                     `json:"state"`
				Stage      string                     `json:"stage"`
				Updated    string                     `json:"updated_at"`
				Database   string                     `json:"database"`
				SourceMode string                     `json:"source_mode"`
				Task       string                     `json:"task"`
				Models     map[string]json.RawMessage `json:"models"`
			}
			if json.Unmarshal(data, &v) != nil {
				continue
			}
			names := make([]string, 0, len(v.Models))
			failedTotal := 0
			for name, raw := range v.Models {
				names = append(names, name)
				var mm struct {
					Failed int `json:"failed"`
				}
				if json.Unmarshal(raw, &mm) == nil {
					failedTotal += mm.Failed
				}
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
			task := v.Task
			if task == "" {
				task = "gen"
			}
			out = append(out, item{Batch: batch, State: v.State, Stage: v.Stage,
				Models: names, Database: v.Database, Updated: v.Updated, Failed: failedTotal,
				Task: task, SourceMode: v.SourceMode})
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

// ServeBatch 为某个批次起一个独立实例（独立端口、独立库），返回可访问地址。
// 同一批次复用已有实例；空闲超过 idleLimit 的实例会被后台回收。
func (h *Handler) ServeBatch(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次名无效"})
		return
	}
	dbPath, ok := h.batchDatabase(batch)
	if !ok {
		if _, err := os.Stat(h.dbPathForBatch(batch)); err == nil {
			dbPath = h.dbPathForBatch(batch)
		} else {
			c.JSON(http.StatusNotFound, gin.H{"error": "该批次还没有生成数据库"})
			return
		}
	}
	// 批次没跑完就不会有库文件；中断的批次还会留下一个 0 字节的空库，
	// 实例启动时会报"数据库为空"。这里用文件大小兜住这两种情况。
	if st, err := os.Stat(dbPath); err != nil || st.Size() < 1<<20 {
		c.JSON(http.StatusNotFound, gin.H{"error": "该批次还没有生成数据库（批次未完成或已中断）"})
		return
	}
	// 复用：注册表里有记录且端口还活着，就直接返回（避免每次点击都起新实例）
	if e, ok := h.loadServe(batch); ok && h.pingPort(e.Port) {
		e.LastUsed = time.Now().Format(time.RFC3339)
		h.saveServe(batch, e)
		c.JSON(http.StatusOK, gin.H{"url": fmt.Sprintf("http://127.0.0.1:%d/slots", e.Port),
			"database": dbPath, "pid": e.PID, "reused": true})
		return
	}
	port := h.reservePort()
	if port == 0 {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "找不到可用端口"})
		return
	}
	cfgPath, err := h.writeBatchConfig(dbPath, port)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "写配置失败: " + err.Error()})
		return
	}
	exe, err := os.Executable()
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "找不到自身可执行文件"})
		return
	}
	cmd := exec.Command(exe, "-config", cfgPath)
	cmd.Dir = filepath.Dir(cfgPath)
	// Windows 下用 DETACHED_PROCESS + CREATE_NEW_PROCESS_GROUP，让批次实例脱离父进程。
	cmd.SysProcAttr = detachedProcAttr()
	serveLog := filepath.Join(h.batchesDir(), batch+".serve.log")
	if f, err := os.OpenFile(serveLog, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644); err == nil {
		cmd.Stdout = f
		cmd.Stderr = f
		defer f.Close()
	}
	if err := cmd.Start(); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "启动实例失败: " + err.Error()})
		return
	}
	go func() { _ = cmd.Wait() }()
	now := time.Now().Format(time.RFC3339)
	h.saveServe(batch, serveEntry{Port: port, PID: cmd.Process.Pid, Started: now, LastUsed: now})
	ready := false
	for i := 0; i < 16; i++ {
		if h.pingPort(port) {
			ready = true
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	if !ready {
		c.JSON(http.StatusInternalServerError, gin.H{
			"error": "批次实例启动后未监听端口，详见 " + serveLog})
		return
	}
	c.JSON(http.StatusOK, gin.H{"url": fmt.Sprintf("http://127.0.0.1:%d/slots", port),
		"database": dbPath, "pid": cmd.Process.Pid, "reused": false})
}

// detachedProcAttr 返回平台相关的"脱离父进程"属性（非 Windows 返回 nil）。
func detachedProcAttr() *syscall.SysProcAttr {
	return detachedAttr
}

var _ = syscall.SysProcAttr{}

type serveEntry struct {
	Port     int    `json:"port"`
	PID      int    `json:"pid"`
	Started  string `json:"started_at"`
	LastUsed string `json:"last_used"`
}

func (h *Handler) servePath(batch string) string {
	return filepath.Join(h.batchesDir(), batch+".serve.json")
}

func (h *Handler) loadServe(batch string) (serveEntry, bool) {
	var e serveEntry
	data, err := os.ReadFile(h.servePath(batch))
	if err != nil || json.Unmarshal(data, &e) != nil || e.Port == 0 {
		return e, false
	}
	return e, true
}

func (h *Handler) saveServe(batch string, e serveEntry) {
	data, _ := json.MarshalIndent(e, "", " ")
	_ = os.MkdirAll(h.batchesDir(), 0o755)
	_ = os.WriteFile(h.servePath(batch), data, 0o644)
}

func (h *Handler) pingPort(port int) bool {
	client := http.Client{Timeout: 700 * time.Millisecond}
	resp, err := client.Get(fmt.Sprintf("http://127.0.0.1:%d/api/v1/version", port))
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	return resp.StatusCode == http.StatusOK
}

// ReapIdle 回收空闲实例：超过 idleMinutes 没有被"打开"的批次实例会被杀掉。
func (h *Handler) ReapIdle(idleMinutes int) {
	if idleMinutes <= 0 {
		idleMinutes = 30
	}
	entries, err := os.ReadDir(h.batchesDir())
	if err != nil {
		return
	}
	cutoff := time.Now().Add(-time.Duration(idleMinutes) * time.Minute)
	for _, ent := range entries {
		if ent.IsDir() || !strings.HasSuffix(ent.Name(), ".serve.json") {
			continue
		}
		batch := strings.TrimSuffix(ent.Name(), ".serve.json")
		e, ok := h.loadServe(batch)
		if !ok {
			continue
		}
		last, err := time.Parse(time.RFC3339, e.LastUsed)
		if err != nil {
			last = cutoff.Add(-time.Minute)
		}
		if last.After(cutoff) {
			continue
		}
		if p, err := os.FindProcess(e.PID); err == nil {
			_ = p.Kill()
		}
		_ = os.Remove(h.servePath(batch))
	}
}

func (h *Handler) dbPathForBatch(batch string) string {
	root := h.repoRoot()
	return filepath.Join(root, "local", "dashboard", "packages", "server", "data", "local_"+batch+".db")
}

func (h *Handler) batchDatabase(batch string) (string, bool) {
	data, err := os.ReadFile(filepath.Join(h.batchesDir(), batch+".status.json"))
	if err != nil {
		return "", false
	}
	var v struct {
		Database string `json:"database"`
	}
	if json.Unmarshal(data, &v) != nil || v.Database == "" {
		return "", false
	}
	return v.Database, true
}

func (h *Handler) reservePort() int {
	for i := 0; i < 80; i++ {
		port := 8100 + i
		conn, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", port), 200*time.Millisecond)
		if err != nil {
			return port
		}
		_ = conn.Close()
	}
	return 0
}

func (h *Handler) writeBatchConfig(dbPath string, port int) (string, error) {
	root := h.repoRoot()
	dist := "../../web/dist"
	if h.cfg != nil && h.cfg.Web.DistPath != "" {
		if abs, err := filepath.Abs(h.cfg.Web.DistPath); err == nil {
			dist = abs
		}
	}
	body := fmt.Sprintf(`server:
  port: %d
  mode: release
database:
  path: %q
web:
  dist_path: %q
lab:
  enabled: false
auth:
  enabled: false
`, port, dbPath, dist)
	path := filepath.Join(root, "local", "dashboard", "packages", "server", "config",
		fmt.Sprintf("config.autoserve.%d.yaml", port))
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		return "", err
	}
	return path, nil
}

// ---- 批次数据：在当前页面里直接读批次库（不起新实例） ----

var (
	batchDBMu    sync.Mutex
	batchDBCache = map[string]batchDBEntry{}
)

type batchDBEntry struct {
	db   *gorm.DB
	used time.Time
}

// openBatchDB 打开（并缓存）某个批次的库，只读。
func (h *Handler) openBatchDB(batch string) (*gorm.DB, error) {
	batchDBMu.Lock()
	defer batchDBMu.Unlock()
	if e, ok := batchDBCache[batch]; ok {
		e.used = time.Now()
		batchDBCache[batch] = e
		return e.db, nil
	}
	path, ok := h.batchDatabase(batch)
	if !ok {
		path = h.dbPathForBatch(batch)
	}
	if st, err := os.Stat(path); err != nil || st.Size() < 1<<20 {
		return nil, fmt.Errorf("该批次还没有生成数据库（批次未完成或已中断）")
	}
	db, err := gorm.Open(sqlite.Open(path+"?mode=ro"), &gorm.Config{})
	if err != nil {
		return nil, err
	}
	batchDBCache[batch] = batchDBEntry{db: db, used: time.Now()}
	return db, nil
}

// GetBatchSummary 批次摘要：模型数、槽位、通过数、分类分布。
func (h *Handler) GetBatchSummary(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次名无效"})
		return
	}
	db, err := h.openBatchDB(batch)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
		return
	}
	type modelRow struct {
		Model    string `json:"model"`
		Slots    int64  `json:"slots"`
		Accepted int64  `json:"accepted"`
	}
	rows := []modelRow{}
	db.Raw(`SELECT model, COUNT(*) AS slots,
		COALESCE(SUM(CASE WHEN local='Accepted' THEN 1 ELSE 0 END),0) AS accepted
		FROM slots GROUP BY model ORDER BY slots DESC`).Scan(&rows)
	var total int64
	db.Model(&model.Slot{}).Count(&total)
	klass := map[string]int64{}
	type krow struct {
		Klass string
		N     int64
	}
	krows := []krow{}
	db.Raw("SELECT klass, COUNT(*) AS n FROM slots GROUP BY klass").Scan(&krows)
	for _, r := range krows {
		klass[r.Klass] = r.N
	}
	c.JSON(http.StatusOK, gin.H{"batch": batch, "total": total, "models": rows, "klass": klass})
}

// GetBatchMetrics 返回批次的 pass@k / 稳定性指标（由 runner 写出的 metrics.json）。
func (h *Handler) GetBatchMetrics(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次名无效"})
		return
	}
	path := filepath.Join(h.batchesDir(), batch+".metrics.json")
	data, err := os.ReadFile(path)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "该批次没有指标文件（可能只跑了 1 个候选）"})
		return
	}
	var payload any
	if err := json.Unmarshal(data, &payload); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "指标文件损坏"})
		return
	}
	c.JSON(http.StatusOK, payload)
}

// ---- 行为相似性矩阵（按题目，按需重跑） ----

var (
	behaviorMu      sync.Mutex
	behaviorRunning = map[string]bool{}
)

func (h *Handler) behaviorPath(batch string, qid int) string {
	root := h.repoRoot()
	return filepath.Join(root, "local", "results", "behavior", fmt.Sprintf("%s__%d.json", batch, qid))
}

// BatchQids 返回批次库里出现过的题目（供下拉框使用）。
func (h *Handler) BatchQids(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次名无效"})
		return
	}
	// 优先用批次状态里记录的题目清单（批次跑多少题就显示多少题）。
	// 翻译批次不写批次库，所以这里不能先开库——没有状态清单时才回退到库里推断。
	var qids []int
	if data, err := os.ReadFile(filepath.Join(h.batchesDir(), batch+".status.json")); err == nil {
		var st struct {
			Qids []int `json:"qids"`
		}
		if json.Unmarshal(data, &st) == nil && len(st.Qids) > 0 {
			qids = st.Qids
		}
	}
	if len(qids) == 0 {
		db, err := h.openBatchDB(batch)
		if err != nil {
			c.JSON(http.StatusNotFound, gin.H{"error": err.Error()})
			return
		}
		db.Raw("SELECT DISTINCT qid FROM slots ORDER BY qid").Scan(&qids)
	}
	// 标出已经预算好行为矩阵的题目，前端可直接秒开
	ready := []int{}
	root := h.repoRoot()
	for _, q := range qids {
		if _, err := os.Stat(filepath.Join(root, "local", "results", "behavior",
			fmt.Sprintf("%s__%d.json", batch, q))); err == nil {
			ready = append(ready, q)
		}
	}
	c.JSON(http.StatusOK, gin.H{"data": qids, "ready": ready})
}

// GetBehavior 返回某批次某题的行为相似性矩阵；没有缓存就在后台开算。
func (h *Handler) GetBehavior(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	qidStr := strings.TrimSpace(c.Query("qid"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") || qidStr == "" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "参数无效"})
		return
	}
	qid, err := strconv.Atoi(qidStr)
	if err != nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "题目号无效"})
		return
	}
	path := h.behaviorPath(batch, qid)
	force := c.Query("force") == "1"
	if force {
		// 强制重算：老缓存可能是旧口径（通过/不通过），删掉让后台重新生成。
		_ = os.Remove(path)
	}
	if !force {
		if data, err := os.ReadFile(path); err == nil {
			var payload any
			if json.Unmarshal(data, &payload) == nil {
				c.JSON(http.StatusOK, gin.H{"status": "done", "data": payload})
				return
			}
		}
	}
	key := fmt.Sprintf("%s__%d", batch, qid)
	behaviorMu.Lock()
	running := behaviorRunning[key]
	if !running {
		behaviorRunning[key] = true
	}
	behaviorMu.Unlock()
	if !running {
		root := h.repoRoot()
		python := "python"
		if h.cfg != nil && h.cfg.Lab.PythonPath != "" {
			python = h.cfg.Lab.PythonPath
		}
		cmd := exec.Command(python, "-u", "-B", "-X", "utf8", "-m", "local.tools.behavior_matrix",
			"--batch", batch, "--qid", qidStr, "--workers", "6", "--max-cases", "5")
		cmd.Dir = root
		cmd.Env = append(os.Environ(), "PYTHONPATH="+root)
		_ = os.MkdirAll(filepath.Dir(path), 0o755)
		if f, err := os.OpenFile(filepath.Join(h.batchesDir(), fmt.Sprintf("%s__%d.behavior.log", batch, qid)),
			os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644); err == nil {
			cmd.Stdout = f
			cmd.Stderr = f
			defer f.Close()
		}
		if err := cmd.Start(); err == nil {
			go func() {
				_ = cmd.Wait()
				behaviorMu.Lock()
				delete(behaviorRunning, key)
				behaviorMu.Unlock()
			}()
		} else {
			behaviorMu.Lock()
			delete(behaviorRunning, key)
			behaviorMu.Unlock()
			c.JSON(http.StatusInternalServerError, gin.H{"error": "启动计算失败: " + err.Error()})
			return
		}
	}
	c.JSON(http.StatusAccepted, gin.H{"status": "running", "qid": qid})
}

func dirExists(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.IsDir()
}

var labelToLangKey = map[string]string{
	"C": "c", "C++": "cpp", "C#": "csharp", "Golang": "golang", "Java": "java",
	"JavaScript": "javascript", "Python3": "python3", "Rust": "rust",
	"Cangjie": "cangjie", "ArkTS": "arkts",
}

type transAttempt struct {
	Attempt                   int    `json:"attempt"`
	Code                      string `json:"code"`
	SourceCode                string `json:"source_code"`
	Status                    string `json:"status"`
	Correct                   int    `json:"correct"`
	Total                     int    `json:"total"`
	SubstituteGenerator       string `json:"substitute_generator,omitempty"`
	SourceSubstituteGenerator string `json:"source_substitute_generator,omitempty"`
}

type transTarget struct {
	Key      string         `json:"key"`
	Label    string         `json:"label"`
	Attempts []transAttempt `json:"attempts"`
}

// GetTransDetail 返回翻译批次某题的源程序、译文与判题结果（详情页并排显示用）。
func (h *Handler) GetTransDetail(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	qidStr := strings.TrimSpace(c.Query("qid"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") || qidStr == "" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "参数无效"})
		return
	}
	qid, err := strconv.Atoi(qidStr)
	if err != nil || qid <= 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "题目号无效"})
		return
	}
	root := h.repoRoot()
	statusPath := filepath.Join(root, "local", "results", "batches", batch+".status.json")
	raw, err := os.ReadFile(statusPath)
	if err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "批次不存在"})
		return
	}
	var st struct {
		Task    string                     `json:"task"`
		Src     string                     `json:"src"`
		Targets []string                   `json:"targets"`
		Models  map[string]json.RawMessage `json:"models"`
	}
	if err := json.Unmarshal(raw, &st); err != nil || st.Task != "trans" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "不是翻译批次"})
		return
	}
	// 多模型批次按模型分目录；不指定时取状态里的第一个模型
	model := strings.TrimSpace(c.Query("model"))
	if model == "" {
		names := make([]string, 0, len(st.Models))
		for name := range st.Models {
			names = append(names, name)
		}
		sort.Strings(names)
		if len(names) > 0 {
			model = names[0]
		}
	}
	srcParam := strings.TrimSpace(c.Query("src"))
	dir := filepath.Join(root, "local", "results", "trans", batch)
	if _, err := os.Stat(dir); err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "批次工作目录不存在"})
		return
	}
	// 新布局：codes/<model>/、sources/<model>/、results/<model>/<qid>/；旧批次在顶层
	codeDir := filepath.Join(dir, "codes")
	if model != "" {
		if p := filepath.Join(dir, "codes", model); dirExists(p) {
			codeDir = p
		}
	}
	srcDir := filepath.Join(dir, "sources")
	if model != "" {
		if p := filepath.Join(dir, "sources", model); dirExists(p) {
			srcDir = p
		}
	}
	resRoot := filepath.Join(dir, "results")
	if model != "" {
		if p := filepath.Join(dir, "results", model); dirExists(p) {
			resRoot = p
		}
	}

	// 从文件名反推本题真实存在的 (源, 目标) 组合。全语言对批次的 status.src 是"全部"，
	// 不能直接当语言用；单源批次也以文件为准，避免目标语言列里出现没有产物的项。
	present := map[string]map[string]bool{}
	files, _ := filepath.Glob(filepath.Join(codeDir, fmt.Sprintf("%d_*_*_*.txt", qid)))
	for _, f := range files {
		parts := strings.Split(strings.TrimSuffix(filepath.Base(f), ".txt"), "_")
		if len(parts) < 4 {
			continue
		}
		srcLabel, tgtLabel := parts[1], parts[2]
		if present[srcLabel] == nil {
			present[srcLabel] = map[string]bool{}
		}
		present[srcLabel][tgtLabel] = true
	}
	sources := make([]string, 0, len(present))
	for s := range present {
		sources = append(sources, s)
	}
	sort.Strings(sources)

	srcLabel := srcParam
	if srcLabel == "" {
		if st.Src != "" && st.Src != "全部" {
			srcLabel = st.Src
		} else if len(sources) > 0 {
			srcLabel = sources[0]
		}
	}
	srcKey, ok := labelToLangKey[srcLabel]
	if !ok || present[srcLabel] == nil {
		c.JSON(http.StatusBadRequest, gin.H{"error": "批次源语言无效"})
		return
	}
	targetLabels := make([]string, 0, len(present[srcLabel]))
	for t := range present[srcLabel] {
		targetLabels = append(targetLabels, t)
	}
	sort.Strings(targetLabels)

	// 代写来源：仅 substituted 库有 substitute_generator 列 / substitute_sources 表；patched 库没有则留空。
	sourceSubs := map[int]string{}
	var subDB *gorm.DB
	hasTransSub, hasSourceSub := false, false
	if bdb, err := h.openBatchDB(batch); err == nil {
		subDB = bdb
		var n int
		subDB.Raw("SELECT count(*) FROM pragma_table_info('trans_slots') WHERE name='substitute_generator'").Scan(&n)
		hasTransSub = n > 0
		n = 0
		subDB.Raw("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='substitute_sources'").Scan(&n)
		hasSourceSub = n > 0
	}
	if subDB != nil && hasSourceSub {
		var sources []struct {
			Attempt   int
			Generator string
		}
		subDB.Raw("SELECT attempt, COALESCE(generator_model,'') AS generator FROM substitute_sources WHERE qid=? AND slot_model=? AND src_lang=?", qid, model, srcKey).Scan(&sources)
		for _, source := range sources {
			sourceSubs[source.Attempt] = source.Generator
		}
	}

	out := make([]transTarget, 0, len(targetLabels))
	for _, label := range targetLabels {
		key, ok := labelToLangKey[label]
		if !ok {
			continue
		}
		pattern := filepath.Join(codeDir, fmt.Sprintf("%d_%s_%s_*.txt", qid, srcLabel, label))
		files, _ := filepath.Glob(pattern)
		sort.Strings(files)
		attempts := make([]transAttempt, 0, len(files))
		for _, f := range files {
			base := strings.TrimSuffix(filepath.Base(f), ".txt")
			parts := strings.Split(base, "_")
			attempt, _ := strconv.Atoi(parts[len(parts)-1])
			code, _ := os.ReadFile(f)
			src, _ := os.ReadFile(filepath.Join(srcDir, fmt.Sprintf("%d_%s_%d.txt", qid, srcLabel, attempt)))
			item := transAttempt{Attempt: attempt, Code: string(code), SourceCode: string(src)}
			item.SourceSubstituteGenerator = sourceSubs[attempt]
			if subDB != nil && hasTransSub {
				var sg string
				subDB.Raw("SELECT COALESCE(substitute_generator,'') FROM trans_slots WHERE model=? AND qid=? AND src=? AND tgt=? AND attempt=?", model, qid, srcLabel, label, attempt).Scan(&sg)
				item.SubstituteGenerator = sg
			}
			resPath := filepath.Join(resRoot, strconv.Itoa(qid),
				fmt.Sprintf("%d_%s_%s_%d.json", qid, srcKey, key, attempt))
			if data, err := os.ReadFile(resPath); err == nil {
				var r struct {
					Status  string `json:"ac_status"`
					Correct int    `json:"total_correct"`
					Total   int    `json:"total_testcases"`
				}
				if json.Unmarshal(data, &r) == nil {
					item.Status, item.Correct, item.Total = r.Status, r.Correct, r.Total
				}
			}
			attempts = append(attempts, item)
		}
		out = append(out, transTarget{Key: key, Label: label, Attempts: attempts})
	}
	c.JSON(http.StatusOK, gin.H{"batch": batch, "qid": qid, "src": srcLabel,
		"sources": sources, "model": model, "targets": out})
}

// GetTransCase 返回某个译文槽位的失败用例明细（编译错误原文或第一个失败用例的期望/实际）。
// 按需执行：逐用例重跑需要几十秒，不在批次阶段做，避免 90 对 × 30 用例的开销。
func (h *Handler) GetTransCase(c *gin.Context) {
	batch := strings.TrimSpace(c.Query("batch"))
	qidStr := strings.TrimSpace(c.Query("qid"))
	src := strings.TrimSpace(c.Query("src"))
	tgt := strings.TrimSpace(c.Query("tgt"))
	attemptStr := strings.TrimSpace(c.Query("attempt"))
	if batch == "" || strings.ContainsAny(batch, "/\\..") || qidStr == "" || src == "" || tgt == "" {
		c.JSON(http.StatusBadRequest, gin.H{"error": "参数无效"})
		return
	}
	qid, err := strconv.Atoi(qidStr)
	if err != nil || qid <= 0 {
		c.JSON(http.StatusBadRequest, gin.H{"error": "题目号无效"})
		return
	}
	attempt, err := strconv.Atoi(attemptStr)
	if err != nil || attempt <= 0 {
		attempt = 1
	}
	langKey, ok := labelToLangKey[tgt]
	if !ok {
		c.JSON(http.StatusBadRequest, gin.H{"error": "目标语言无效"})
		return
	}
	root := h.repoRoot()
	dir := filepath.Join(root, "local", "results", "trans", batch)
	codeDir := filepath.Join(dir, "codes")
	if model := strings.TrimSpace(c.Query("model")); model != "" {
		if p := filepath.Join(dir, "codes", model); dirExists(p) {
			codeDir = p
		}
	}
	codePath := filepath.Join(codeDir, fmt.Sprintf("%d_%s_%s_%d.txt", qid, src, tgt, attempt))
	if _, err := os.Stat(codePath); err != nil {
		c.JSON(http.StatusNotFound, gin.H{"error": "译文文件不存在"})
		return
	}

	python := "python"
	if h.cfg != nil && h.cfg.Lab.PythonPath != "" {
		python = h.cfg.Lab.PythonPath
	}
	ctx, cancel := context.WithTimeout(c.Request.Context(), 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, "-u", "-B", "-X", "utf8", "-m",
		"local.tools.case_detail", "--qid", strconv.Itoa(qid), "--lang", langKey,
		"--file", codePath)
	cmd.Dir = root
	cmd.Env = append(os.Environ(), "PYTHONPATH="+root)
	output, runErr := cmd.Output()
	if runErr != nil {
		msg := strings.TrimSpace(string(output))
		if msg == "" {
			msg = runErr.Error()
		}
		c.JSON(http.StatusInternalServerError, gin.H{"error": "诊断失败: " + msg[:min(len(msg), 400)]})
		return
	}
	var payload any
	if err := json.Unmarshal(output, &payload); err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "诊断输出无法解析"})
		return
	}
	c.JSON(http.StatusOK, payload)
}
