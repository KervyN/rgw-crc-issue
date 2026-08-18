// Reproduces the failure with minio-go, mimicking `mc pipe`: an unknown-length
// stream forces a multipart upload even for small objects, and minio-go
// attaches an additional CRC32C checksum.
//
// Environment:
//   S3_ENDPOINT  host without scheme, e.g. s3.example.com (required)
//   S3_BUCKET    target bucket
//   S3_REGION    default eu-central-1
//   OBJ_KEY      default minio-go/repro.bin
//   OBJ_SIZE     default 143923
//   CHECKSUM     crc32c (default) | fullobject | none
//   TRAILERS     set to 0 to disable trailing headers
//   TRACE_FILE   optional path for a full HTTP trace
//   AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
package main

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"os"
	"strconv"

	"github.com/minio/minio-go/v7"
	"github.com/minio/minio-go/v7/pkg/credentials"
)

// readOnly hides Seeker and Len from minio-go so the upload is a true
// unknown-length stream, as data arriving on a pipe would be.
type readOnly struct{ r io.Reader }

func (r readOnly) Read(p []byte) (int, error) { return r.r.Read(p) }

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func main() {
	size, err := strconv.Atoi(env("OBJ_SIZE", "143923"))
	if err != nil {
		fmt.Println("bad OBJ_SIZE:", err)
		os.Exit(2)
	}
	data := make([]byte, size)
	for i := range data {
		data[i] = byte((uint64(i) * 2654435761 >> 13) & 0xFF)
	}

	bucket := os.Getenv("S3_BUCKET")
	endpoint := os.Getenv("S3_ENDPOINT")
	if bucket == "" || endpoint == "" {
		fmt.Println("S3_BUCKET and S3_ENDPOINT are required")
		os.Exit(2)
	}

	client, err := minio.New(endpoint, &minio.Options{
		Creds: credentials.NewStaticV4(os.Getenv("AWS_ACCESS_KEY_ID"),
			os.Getenv("AWS_SECRET_ACCESS_KEY"), ""),
		Secure:          true,
		Region:          env("S3_REGION", "eu-central-1"),
		TrailingHeaders: os.Getenv("TRAILERS") != "0",
	})
	if err != nil {
		fmt.Println("client error:", err)
		os.Exit(2)
	}

	if path := os.Getenv("TRACE_FILE"); path != "" {
		f, err := os.Create(path)
		if err == nil {
			defer f.Close()
			client.TraceOn(f)
		}
	}

	mode := env("CHECKSUM", "crc32c")
	opts := minio.PutObjectOptions{ContentType: "application/octet-stream"}
	switch mode {
	case "crc32c":
		opts.Checksum = minio.ChecksumCRC32C
	case "fullobject":
		opts.Checksum = minio.ChecksumFullObjectCRC32C
	case "none":
		// leave unset; note minio-go still adds CRC32C when trailing headers are on
	default:
		fmt.Println("unknown CHECKSUM mode:", mode)
		os.Exit(2)
	}

	key := env("OBJ_KEY", "minio-go/repro.bin")
	fmt.Printf("PutObject stream: bucket=%s key=%s size=%d (sent as -1) checksum=%s\n",
		bucket, key, size, mode)

	info, err := client.PutObject(context.Background(), bucket, key,
		readOnly{bytes.NewReader(data)}, -1, opts)
	if err != nil {
		fmt.Println("RESULT: FAILED")
		if resp, ok := err.(minio.ErrorResponse); ok {
			fmt.Printf("  Code       : %s\n  Message    : %q\n"+
				"  StatusCode : %d\n  RequestID  : %s\n",
				resp.Code, resp.Message, resp.StatusCode, resp.RequestID)
		} else {
			fmt.Printf("  err: %v\n", err)
		}
		os.Exit(1)
	}
	fmt.Printf("RESULT: OK  etag=%s size=%d crc32c=%q\n", info.ETag, info.Size, info.ChecksumCRC32C)
}
