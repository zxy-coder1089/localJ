package handler

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/m1inato/mcibench-board/internal/config"
	"gorm.io/driver/sqlite"
	"gorm.io/gorm"
)

func writeFile(t *testing.T, p, s string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(s), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestTransDetailSubstituteProvenance(t *testing.T) {
	gin.SetMode(gin.TestMode)
	root := t.TempDir()
	batch := "trans10_all_v2"
	stDir := filepath.Join(root, "local", "results", "batches")
	tDir := filepath.Join(root, "local", "results", "trans", batch)
	writeFile(t, filepath.Join(root, "local", "tools", "run_batch.py"), "")
	writeFile(t, filepath.Join(tDir, "codes", "claude-opus-4-8", "922_Python3_C_1.txt"), "int f(){return 1;}\n")
	writeFile(t, filepath.Join(tDir, "sources", "claude-opus-4-8", "922_Python3_1.txt"), "def f(): return 1\n")
	writeFile(t, filepath.Join(tDir, "results", "claude-opus-4-8", "922", "922_python3_c_1.json"),
		"{\"ac_status\":\"Accepted\",\"total_correct\":1,\"total_testcases\":1}")

	dbPath := filepath.Join(root, "substituted.db")
	db, err := gorm.Open(sqlite.Open(dbPath), &gorm.Config{})
	if err != nil {
		t.Fatal(err)
	}
	sqlDB, _ := db.DB()
	if err := db.Exec("CREATE TABLE trans_slots(model TEXT, qid INTEGER, src TEXT, tgt TEXT, attempt INTEGER, status TEXT, correct INTEGER, total INTEGER, substitute_generator TEXT)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("INSERT INTO trans_slots VALUES ('claude-opus-4-8',922,'Python3','C',1,'Accepted',1,1,'deepseek-v4-flash')").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("CREATE TABLE substitute_sources(qid INTEGER, slot_model TEXT, src_lang TEXT, attempt INTEGER, generator_model TEXT, gap_id TEXT, result_path TEXT, ac_status TEXT)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("INSERT INTO substitute_sources VALUES (922,'claude-opus-4-8','python3',1,'deepseek-v4-flash','G0672','x','Accepted')").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("CREATE TABLE pad(x BLOB)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("INSERT INTO pad VALUES (zeroblob(1200000))").Error; err != nil {
		t.Fatal(err)
	}

	st := map[string]any{"task": "trans", "src": "全部", "targets": []string{"C"},
		"models":   map[string]any{"claude-opus-4-8": map[string]any{}},
		"database": dbPath}
	b, _ := json.Marshal(st)
	writeFile(t, filepath.Join(stDir, batch+".status.json"), string(b))
	t.Cleanup(func() {
		batchDBMu.Lock()
		defer batchDBMu.Unlock()
		if cached, ok := batchDBCache[batch]; ok {
			if pool, err := cached.db.DB(); err == nil {
				_ = pool.Close()
			}
			delete(batchDBCache, batch)
		}
		_ = sqlDB.Close()
	})

	cfg := &config.Config{Lab: config.LabConfig{WorkspaceRoot: root}}
	h := NewHandler(db, cfg)
	r := gin.New()
	r.GET("/eval/trans", h.GetTransDetail)
	w := httptest.NewRecorder()
	r.ServeHTTP(w, httptest.NewRequest("GET", fmt.Sprintf("/eval/trans?batch=%s&qid=922&model=claude-opus-4-8&src=Python3", batch), nil))
	if w.Code != 200 {
		t.Fatalf("status %d: %s", w.Code, w.Body.String())
	}
	var resp struct {
		Targets []struct {
			Key      string `json:"key"`
			Attempts []struct {
				SubstituteGenerator       string `json:"substitute_generator"`
				SourceSubstituteGenerator string `json:"source_substitute_generator"`
			} `json:"attempts"`
		} `json:"targets"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &resp); err != nil {
		t.Fatal(err)
	}
	if len(resp.Targets) != 1 || len(resp.Targets[0].Attempts) != 1 {
		t.Fatalf("response: %s", w.Body.String())
	}
	a := resp.Targets[0].Attempts[0]
	if a.SubstituteGenerator != "deepseek-v4-flash" || a.SourceSubstituteGenerator != "deepseek-v4-flash" {
		t.Fatalf("missing substitute provenance: %s", w.Body.String())
	}
}

func TestTransDetailNoSubstituteColumnsStillWorks(t *testing.T) {
	gin.SetMode(gin.TestMode)
	root := t.TempDir()
	batch := "trans10_patched_test"
	stDir := filepath.Join(root, "local", "results", "batches")
	tDir := filepath.Join(root, "local", "results", "trans", batch)
	writeFile(t, filepath.Join(root, "local", "tools", "run_batch.py"), "")
	writeFile(t, filepath.Join(tDir, "codes", "claude-opus-4-8", "922_Python3_C_1.txt"), "int f(){return 1;}\n")
	writeFile(t, filepath.Join(tDir, "sources", "claude-opus-4-8", "922_Python3_1.txt"), "def f(): return 1\n")
	writeFile(t, filepath.Join(tDir, "results", "claude-opus-4-8", "922", "922_python3_c_1.json"),
		"{\"ac_status\":\"Accepted\",\"total_correct\":1,\"total_testcases\":1}")

	dbPath := filepath.Join(root, "patched.db")
	db, err := gorm.Open(sqlite.Open(dbPath), &gorm.Config{})
	if err != nil {
		t.Fatal(err)
	}
	sqlDB, _ := db.DB()
	if err := db.Exec("CREATE TABLE trans_slots(model TEXT, qid INTEGER, src TEXT, tgt TEXT, attempt INTEGER, status TEXT, correct INTEGER, total INTEGER)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("INSERT INTO trans_slots VALUES ('claude-opus-4-8',922,'Python3','C',1,'Accepted',1,1)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("CREATE TABLE pad(x BLOB)").Error; err != nil {
		t.Fatal(err)
	}
	if err := db.Exec("INSERT INTO pad VALUES (zeroblob(1200000))").Error; err != nil {
		t.Fatal(err)
	}
	st := map[string]any{"task": "trans", "src": "全部", "targets": []string{"C"},
		"models":   map[string]any{"claude-opus-4-8": map[string]any{}},
		"database": dbPath}
	b, _ := json.Marshal(st)
	writeFile(t, filepath.Join(stDir, batch+".status.json"), string(b))
	t.Cleanup(func() {
		batchDBMu.Lock()
		defer batchDBMu.Unlock()
		if cached, ok := batchDBCache[batch]; ok {
			if pool, err := cached.db.DB(); err == nil {
				_ = pool.Close()
			}
			delete(batchDBCache, batch)
		}
		_ = sqlDB.Close()
	})
	cfg := &config.Config{Lab: config.LabConfig{WorkspaceRoot: root}}
	h := NewHandler(db, cfg)
	r := gin.New()
	r.GET("/eval/trans", h.GetTransDetail)
	w := httptest.NewRecorder()
	r.ServeHTTP(w, httptest.NewRequest("GET", fmt.Sprintf("/eval/trans?batch=%s&qid=922&model=claude-opus-4-8&src=Python3", batch), nil))
	if w.Code != 200 {
		t.Fatalf("status %d: %s", w.Code, w.Body.String())
	}
	var resp map[string]any
	_ = json.Unmarshal(w.Body.Bytes(), &resp)
	if _, ok := resp["targets"]; !ok {
		t.Fatal("no targets")
	}
}
