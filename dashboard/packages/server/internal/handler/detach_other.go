//go:build !windows

package handler

import "syscall"

var detachedAttr *syscall.SysProcAttr
