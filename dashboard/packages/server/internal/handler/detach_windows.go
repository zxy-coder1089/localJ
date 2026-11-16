//go:build windows

package handler

import "syscall"

// DETACHED_PROCESS (0x00000008) | CREATE_NEW_PROCESS_GROUP (0x00000200)
const detachedFlags = 0x00000008 | 0x00000200

var detachedAttr = &syscall.SysProcAttr{CreationFlags: detachedFlags}
