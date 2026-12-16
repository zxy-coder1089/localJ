package handler

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestTestedModels(t *testing.T) {
	root := t.TempDir()
	for dir, body := range map[string]string{
		"batches":         `{"models":{"abc":{"judged":7},"new":{"generated":2,"judged":0}}}`,
		"batches_archive": `{"models":{"abc":{"judged":1},"prev":{"judged":2}}}`,
	} {
		path := filepath.Join(root, "local", "results", dir)
		if err := os.MkdirAll(path, 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(path, "x.status.json"), []byte(body), 0644); err != nil {
			t.Fatal(err)
		}
	}
	got, err := testedModels(root)
	if err != nil || !reflect.DeepEqual(got, []string{"abc", "prev"}) {
		t.Fatalf("models = %v, err = %v", got, err)
	}
}
