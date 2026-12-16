package handler

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"github.com/gin-gonic/gin"
)

// Keep read-only evaluation history independent from editable API profiles.
func testedModels(root string) ([]string, error) {
	seen := make(map[string]bool)
	for _, dir := range []string{"batches", "batches_archive"} {
		folder := filepath.Join(root, "local", "results", dir)
		entries, err := os.ReadDir(folder)
		if os.IsNotExist(err) {
			continue
		}
		if err != nil {
			return nil, err
		}
		for _, entry := range entries {
			if !entry.Type().IsRegular() || !strings.HasSuffix(entry.Name(), ".status.json") {
				continue
			}
			data, err := os.ReadFile(filepath.Join(folder, entry.Name()))
			if err != nil {
				if os.IsNotExist(err) {
					continue
				}
				return nil, err
			}
			var status struct {
				Models map[string]struct {
					Judged int `json:"judged"`
				} `json:"models"`
			}
			if json.Unmarshal(data, &status) != nil {
				continue
			}
			for name, model := range status.Models {
				if name = strings.TrimSpace(name); name != "" && model.Judged > 0 {
					seen[name] = true
				}
			}
		}
	}
	names := make([]string, 0, len(seen))
	for name := range seen {
		names = append(names, name)
	}
	sort.Strings(names)
	return names, nil
}

func (h *Handler) ListTestedModels(c *gin.Context) {
	root := h.repoRoot()
	if root == "" {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "找不到仓库根目录"})
		return
	}
	models, err := testedModels(root)
	if err != nil {
		c.JSON(http.StatusInternalServerError, gin.H{"error": "无法读取模型评测历史"})
		return
	}
	c.JSON(http.StatusOK, gin.H{"data": models})
}
