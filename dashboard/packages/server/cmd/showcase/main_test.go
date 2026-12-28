package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/m1inato/mcibench-board/internal/auth"
)

func TestShowcaseLoginAndPermissions(t *testing.T) {
	gin.SetMode(gin.TestMode)
	s, err := auth.Open(filepath.Join(t.TempDir(), "test.db"), 8)
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	if _, err := s.CreateUser("reader", "unit-test-only-000", auth.RoleEvaluator); err != nil {
		t.Fatal(err)
	}
	web := t.TempDir()
	if err := os.WriteFile(filepath.Join(web, "index.html"), []byte("intro shell"), 0600); err != nil {
		t.Fatal(err)
	}
	data := archive{Data: map[string]json.RawMessage{"/api/v1/lab/catalog": json.RawMessage(`{"total":2}`), matrixQIDs + "?batch=" + matrixBatch: json.RawMessage(`{"data":[40,134]}`)}}
	matrix, err := matrices(data, "test")
	if err != nil {
		t.Fatal(err)
	}
	last := ""
	matrix.call = func(_ context.Context, op string, q int) ([]byte, error) {
		last = op
		return []byte(`{"status":"running"}`), nil
	}
	r := routes(s, data, web, true, matrix)
	var cookie *http.Cookie
	checkHome := func() {
		t.Helper()
		req := httptest.NewRequest(http.MethodGet, "https://example.test/", nil)
		if cookie != nil {
			req.AddCookie(cookie)
		}
		w := httptest.NewRecorder()
		r.ServeHTTP(w, req)
		if w.Code != 200 || w.Header().Get("Location") != "" || w.Body.String() != "intro shell" {
			t.Fatalf("home must serve the introduction directly: %d %s", w.Code, w.Header().Get("Location"))
		}
	}
	checkHome()
	request := func(method, path, body string, code int) *httptest.ResponseRecorder {
		t.Helper()
		req := httptest.NewRequest(method, "https://example.test/api/v1/"+path, strings.NewReader(body))
		req.Header.Set("Origin", "https://example.test")
		req.Header.Set("X-Matrix-Request", "1")
		if cookie != nil {
			req.AddCookie(cookie)
		}
		w := httptest.NewRecorder()
		r.ServeHTTP(w, req)
		if w.Code != code {
			t.Fatalf("%s %s: got %d, want %d", method, path, w.Code, code)
		}
		return w
	}
	request("GET", "lab/catalog", "", 401)
	matrixURL := "eval/behavior?batch=" + matrixBatch + "&qid=134"
	request("POST", matrixURL, "", 401)
	request("POST", "auth/login", `{"username":"reader","password":"incorrect"}`, 401)
	login := request("POST", "auth/login", `{"username":"reader","password":"unit-test-only-000"}`, 200)
	cookie = login.Result().Cookies()[0]
	checkHome()
	if !cookie.Secure || !cookie.HttpOnly || cookie.SameSite != http.SameSiteLaxMode {
		t.Fatal("session cookie must be protected")
	}
	request("GET", "lab/catalog", "", 200)
	request("GET", "auth/users", "", 403)
	request("GET", "eval/behavior?force=1", "", 403)
	request("GET", matrixURL+"&force=1", "", 403)
	request("POST", "eval/behavior?batch=other&qid=134", "", 403)
	request("POST", "eval/behavior?batch="+matrixBatch+"&qid=9999", "", 400)
	if last != "" {
		t.Fatal("unapproved calculation")
	}
	request("GET", matrixURL, "", 200)
	if last != "read" {
		t.Fatal("reads must not schedule jobs")
	}
	request("POST", matrixURL, "", 200)
	if last != "compute" {
		t.Fatal("missing compute command")
	}
	request("POST", matrixURL+"&force=1", "", 200)
	if last != "replay" {
		t.Fatal("missing recompute command")
	}
	request("GET", "eval/trans/case", "", 404)
	for _, path := range []string{"lab/models", "eval/start"} {
		request("POST", path, "{}", 403)
	}
	request("POST", "auth/logout", "{}", 200)
	request("GET", "lab/catalog", "", 401)
}
