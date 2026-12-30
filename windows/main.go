// Windows x64 launcher. Extract only the bundled, versioned runtime into the user profile.
package main

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	_ "embed"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

//go:embed runtime.zip
var runtimeZip []byte

func ptr(s string) uintptr { return uintptr(unsafe.Pointer(syscall.StringToUTF16Ptr(s))) }
func showError(err error) {
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, ptr("Не удалось запустить приложение.\n"+err.Error()), ptr("Снабженец"), 16)
}
func install(dir string) (string, error) {
	target := filepath.Join(dir, fmt.Sprintf("app-%x", sha256.Sum256(runtimeZip))[:16])
	if _, err := os.Stat(filepath.Join(target, "start.py")); err == nil {
		return target, nil
	}
	stage, err := os.MkdirTemp(dir, "build-")
	if err != nil {
		return "", err
	}
	defer os.RemoveAll(stage)
	reader, err := zip.NewReader(bytes.NewReader(runtimeZip), int64(len(runtimeZip)))
	if err != nil {
		return "", err
	}
	for _, file := range reader.File {
		if !filepath.IsLocal(file.Name) {
			return "", fmt.Errorf("invalid local path")
		}
		name := filepath.Join(stage, file.Name)
		if err := os.MkdirAll(filepath.Dir(name), 0700); err != nil {
			return "", err
		}
		input, err := file.Open()
		if err != nil {
			return "", err
		}
		output, err := os.OpenFile(name, os.O_CREATE|os.O_WRONLY|os.O_EXCL, 0600)
		if err != nil {
			input.Close()
			return "", err
		}
		_, err = io.Copy(output, input)
		input.Close()
		closeErr := output.Close()
		if err != nil {
			return "", err
		}
		if closeErr != nil {
			return "", closeErr
		}
	}
	return target, os.Rename(stage, target)
}
func run() error {
	dir, err := os.UserCacheDir()
	if err != nil {
		return err
	}
	dir = filepath.Join(dir, "Snabzhenets")
	if err = os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	mutex, _, e := syscall.NewLazyDLL("kernel32.dll").NewProc("CreateMutexW").Call(0, 0, ptr("Local\\Snabzhenets-Desktop-18237"))
	if mutex == 0 {
		return e
	}
	defer syscall.CloseHandle(syscall.Handle(mutex))
	if e == syscall.ERROR_ALREADY_EXISTS {
		syscall.NewLazyDLL("shell32.dll").NewProc("ShellExecuteW").Call(0, ptr("open"), ptr("http://127.0.0.1:18237/#/host"), 0, 0, 1)
		return nil
	}
	folder, err := install(dir)
	if err != nil {
		return err
	}
	cmd := exec.Command(filepath.Join(folder, "pythonw.exe"), "-I", "-B", "-X", "utf8", filepath.Join(folder, "start.py"))
	cmd.Dir = folder
	return cmd.Run()
}
func main() {
	if err := run(); err != nil {
		showError(err)
	}
}
