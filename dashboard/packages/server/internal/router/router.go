package router

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"

	"github.com/gin-gonic/gin"
	"github.com/m1inato/mcibench-board/internal/config"
	"github.com/m1inato/mcibench-board/internal/handler"
	"github.com/m1inato/mcibench-board/internal/middleware"
	"gorm.io/gorm"
)

// Setup 创建 Gin 引擎并注册所有路由。
//
// 与主仪表盘的差异：路由面向「本地判题 + 对拍」而不是「LeetCode 提交」。
// 核心新增是 /stats/agreement —— 本地判与 LeetCode 判的一致性分类。
func Setup(db *gorm.DB, cfg *config.Config) *gin.Engine {
	r := gin.Default()
	r.Use(middleware.CORS())

	h := handler.NewHandler(db, cfg)

	v1 := r.Group("/api/v1")
	{
		v1.GET("/version", func(c *gin.Context) {
			c.JSON(http.StatusOK, gin.H{"build_id": cfg.BuildID})
		})
		// 总览
		v1.GET("/stats/overview", h.GetOverview)
		// 一致性分析（本仪表盘的核心）
		v1.GET("/stats/agreement", h.GetAgreement)
		v1.GET("/stats/model/:model", h.GetModelStats)
		v1.GET("/stats/completion", h.GetCompletionStats)

		// 明细
		v1.GET("/slots", h.ListSlots)
		v1.GET("/problems", h.ListProblems)
		v1.GET("/problems/:qid", h.GetProblem)
		v1.GET("/local_results", h.ListLocalResults)
		v1.GET("/fixes", h.ListFixes)

		// 配置
		v1.GET("/config/models", h.GetModels)
	}

	if cfg.Web.DistPath != "" {
		registerStaticFrontend(r, cfg.Web.DistPath)
	}

	return r
}

func registerStaticFrontend(r *gin.Engine, distPath string) {
	distPath = filepath.Clean(distPath)
	indexPath := filepath.Join(distPath, "index.html")

	r.NoRoute(func(c *gin.Context) {
		if strings.HasPrefix(c.Request.URL.Path, "/api/") {
			c.JSON(http.StatusNotFound, gin.H{"error": "api route not found"})
			return
		}

		requestPath := strings.TrimPrefix(c.Request.URL.Path, "/")
		if requestPath != "" {
			filePath := filepath.Join(distPath, requestPath)
			if stat, err := os.Stat(filePath); err == nil && !stat.IsDir() {
				c.File(filePath)
				return
			}
		}

		c.File(indexPath)
	})
}
