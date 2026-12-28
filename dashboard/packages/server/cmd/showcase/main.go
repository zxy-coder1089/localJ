// Command showcase serves an authenticated, read-only MCIBench snapshot.
// Its auth database is separate from all other dashboard instances.
package main

import (
	"bufio"
	"compress/gzip"
	"crypto/tls"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/m1inato/mcibench-board/internal/auth"
	"github.com/m1inato/mcibench-board/internal/handler"
)

var id = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,120}$")

type archive struct {
	Data  map[string]json.RawMessage
	Trans map[string]map[string][]string
}

func load(path string) (archive, error) {
	var a archive
	f, e := os.Open(path)
	if e != nil {
		return a, e
	}
	defer f.Close()
	z, e := gzip.NewReader(f)
	if e != nil {
		return a, e
	}
	defer z.Close()
	e = json.NewDecoder(z).Decode(&a)
	return a, e
}

func routes(s *auth.Store, a archive, web string, secure bool, matrix *matrixAPI) *gin.Engine {
	r := gin.New()
	r.RedirectTrailingSlash = false
	r.SetTrustedProxies(nil)
	r.Use(gin.Recovery(), auth.StripIdentityHeaders())
	r.Use(func(c *gin.Context) {
		c.Header("Cache-Control", "no-store")
		c.Header("X-Frame-Options", "DENY")
		c.Header("X-Content-Type-Options", "nosniff")
		c.Header("Referrer-Policy", "no-referrer")
		c.Header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'")
		p := c.Request.URL.Path
		if c.Request.Method == "POST" && (p == "/api/v1/auth/login" || p == "/api/v1/auth/logout" || (matrix != nil && p == matrixEndpoint)) {
			scheme := "http"
			if secure {
				scheme = "https"
			}
			if o := c.GetHeader("Origin"); o != "" && o != scheme+"://"+c.Request.Host {
				c.AbortWithStatus(403)
				return
			}
			c.Request.Body = http.MaxBytesReader(c.Writer, c.Request.Body, 4096)
		} else if c.Request.Method != "GET" || (strings.HasPrefix(p, "/api/v1/auth/") && p != "/api/v1/auth/me") {
			c.AbortWithStatusJSON(403, gin.H{"error": "只读展示"})
			return
		}
		c.Next()
	})
	s.SecureCookie = secure
	r.Use(s.Middleware())
	s.Register(r)
	if matrix != nil {
		r.POST(matrixEndpoint, matrix.serve)
	}
	r.GET("/assets/:name", func(c *gin.Context) {
		n := c.Param("name")
		if !id.MatchString(n) {
			c.AbortWithStatus(404)
			return
		}
		c.File(filepath.Join(web, "assets", n))
	})
	r.GET("/favicon.ico", func(c *gin.Context) { c.File(filepath.Join(web, "favicon.ico")) })
	r.NoRoute(func(c *gin.Context) {
		p := c.Request.URL.Path
		if !strings.HasPrefix(p, "/api/") {
			if p != "/" && p != "/login" && p != "/question-bank" && p != "/eval" && p != "/batch-metrics" && p != "/model-management" {
				c.AbortWithStatus(404)
				return
			}
			c.Status(200)
			c.File(filepath.Join(web, "index.html"))
			return
		}
		if _, ok := auth.CurrentUser(c); !ok {
			c.AbortWithStatus(401)
			return
		}
		key := p
		if matrix != nil && (p == matrixQIDs || p == matrixEndpoint) && c.Query("batch") == matrixBatch {
			matrix.serve(c)
			return
		}
		switch p {
		case "/api/v1/eval/metrics", "/api/v1/eval/qids":
			key += "?batch=" + c.Query("batch")
		case "/api/v1/eval/behavior":
			if c.Query("force") == "1" {
				c.AbortWithStatus(403)
				return
			}
			key += "?batch=" + c.Query("batch") + "&qid=" + c.Query("qid")
		case "/api/v1/eval/trans":
			b, q, m := c.Query("batch"), c.Query("qid"), c.Query("model")
			models := a.Trans[b][q]
			if len(models) == 0 || !id.MatchString(b) {
				c.AbortWithStatus(404)
				return
			}
			if m == "" {
				m = models[0]
				query := c.Request.URL.Query()
				query.Set("model", m)
				c.Request.URL.RawQuery = query.Encode()
			}
			for _, name := range models {
				if name == m && id.MatchString(m) {
					c.Status(200)
					new(handler.Handler).GetTransDetail(c)
					return
				}
			}
			c.AbortWithStatus(404)
			return
		}
		if v, ok := a.Data[key]; ok {
			c.Data(200, "application/json; charset=utf-8", v)
			return
		}
		c.AbortWithStatusJSON(404, gin.H{"error": "此项未收入展示版"})
	})
	return r
}
func main() {
	addr := flag.String("addr", "127.0.0.1:28496", "listen address")
	dir := flag.String("dir", "", "private showcase directory")
	initUser := flag.String("create", "", "create a display account from stdin and exit")
	cert := flag.String("cert", "", "HTTPS certificate")
	key := flag.String("key", "", "HTTPS key")
	matrixStore := flag.String("matrix-store", "", "path to the fixed-batch cache helper")
	flag.Parse()
	if *dir == "" {
		log.Fatal("-dir is required")
	}
	s, e := auth.Open(filepath.Join(*dir, "viewer.sqlite3"), 8)
	if e != nil {
		log.Fatal(e)
	}
	defer s.Close()
	if *initUser != "" {
		scanner := bufio.NewScanner(os.Stdin)
		if !scanner.Scan() {
			log.Fatal("password required on stdin")
		}
		if _, e = s.CreateUser(*initUser, scanner.Text(), auth.RoleEvaluator); e != nil {
			log.Fatal(e)
		}
		fmt.Println("display account created")
		return
	}
	if n, e := s.Count(); e != nil || n == 0 {
		log.Fatal("create display account first")
	}
	host, _, e := net.SplitHostPort(*addr)
	if e != nil {
		log.Fatal(e)
	}
	secure := *cert != "" && *key != ""
	if !secure && !net.ParseIP(host).IsLoopback() {
		log.Fatal("HTTPS required outside loopback")
	}
	a, e := load(filepath.Join(*dir, "archive.json.gz"))
	if e != nil {
		log.Fatal(e)
	}
	if len(a.Data) == 0 {
		log.Fatal("archive is empty")
	}
	gin.SetMode(gin.ReleaseMode)
	matrix, e := matrices(a, *matrixStore)
	if e != nil {
		log.Fatal(e)
	}
	srv := http.Server{Addr: *addr, Handler: routes(s, a, filepath.Join(*dir, "web"), secure, matrix), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 12 * time.Second, WriteTimeout: 35 * time.Second, IdleTimeout: 45 * time.Second, MaxHeaderBytes: 16384, TLSConfig: &tls.Config{MinVersion: tls.VersionTLS12}}
	log.Println("showcase", *addr, len(a.Data), "read-only resources")
	if secure {
		log.Fatal(srv.ListenAndServeTLS(*cert, *key))
	}
	log.Fatal(srv.ListenAndServe())
}
