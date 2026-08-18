# RGW multipart CRC32C checksum issue (Ceph Tentacle)

Reproducer for a behaviour change seen after upgrading Ceph RGW from Squid
(19.2.5) to Tentacle (20.2.3): multipart uploads that request a CRC32C checksum
started failing with `HTTP 400 BadDigest`. Single-part `PutObject` is
unaffected.

## Summary

For multipart uploads, S3 defines two checksum types:

* **full object** — the checksum over the object's bytes.
* **composite** — a checksum over the concatenated part checksums, written on
  the wire with a `-<partcount>` suffix.

CRC32 and CRC32C support both. When a client sends only
`x-amz-checksum-algorithm: CRC32C`, AWS treats the upload as `COMPOSITE` and
says so in the `CreateMultipartUpload` response. RGW Tentacle treats it as
`FULL_OBJECT`, and rejects the composite value that ordinary clients send.

RGW also appears to ignore `x-amz-checksum-type`: even when `COMPOSITE` is
requested explicitly, the composite value is rejected.

## Observed results

Single part, 143923 bytes, CRC32C. Full object value `Cs0BIg==`, composite
value `nOySxQ==`. One fresh upload per cell.

| `x-amz-checksum-type` at CreateMPU | value at CompleteMPU | AWS S3 | RGW 20.2.3 |
| --- | --- | --- | --- |
| (absent) | composite | 200 OK | 400 BadDigest |
| (absent) | full object | 400 BadDigest | 200 OK |
| `COMPOSITE` | composite | 200 OK | 400 BadDigest |
| `COMPOSITE` | full object | 400 BadDigest | 200 OK |
| `FULL_OBJECT` | full object | 200 OK (1) | 200 OK |

(1) On AWS the `CompleteMultipartUpload` request must also carry
`x-amz-checksum-type: FULL_OBJECT`, otherwise `COMPOSITE` is assumed.

Whether the gateway validates the header at all (`ignoretest.py`):

| value at CompleteMPU | Squid 19.2.x | Tentacle 20.2.3 |
| --- | --- | --- |
| composite `nOySxQ==` | 200 OK | 400 BadDigest |
| full object `Cs0BIg==` | 200 OK | 200 OK |
| deliberately wrong `AAAAAA==` | 200 OK | 400 BadDigest |

Squid accepts a knowingly wrong checksum and stores none, so it ignored the
header. This matches the source: 19.2.4 and 19.2.5 contain no
`src/rgw/*cksum*` files and `rgw_rest_s3.cc` has no `x-amz-checksum` handling.
The implementation first ships in 20.2.0.

Client versions do not matter: minio-go 7.0.90, 7.1.0 and 7.3.0 all fail
identically. 7.3.0 sends `x-amz-checksum-type: COMPOSITE` explicitly and is
still rejected.

## Relevant code (v20.2.3)

* `src/rgw/rgw_cksum.h`, `cksum_flags_of()` returns `FLAG_FULL_OBJECT` for
  `crc32`, `crc32c` and `crc64nvme`, so an algorithm-only request becomes a
  full object upload.
* `src/rgw/rgw_cksum_pipe.h`, `parse_cksum_flags()` does set `FLAG_COMPOSITE`
  when the client asks for it, but the composite value does not appear to be
  computed or compared.
* `src/rgw/rgw_rest_s3.cc`, `RGWPutObj_ObjStore_S3::send_response()` emits
  `x-amz-checksum-type: FULL_OBJECT` on every `UploadPart` response. AWS sends
  no such header there.

## Running

Python scripts need only the standard library.

```sh
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
export S3_HOST=s3.example.com   # or bucket.s3.eu-central-1.amazonaws.com
export S3_REGION=eu-central-1
export S3_PREFIX=/my-bucket     # empty for virtual-hosted style

python3 matrix.py         # checksum-type matrix, one part
python3 twopart.py        # same with two parts
python3 ignoretest.py     # is the checksum validated at all?
```

The minio-go reproducer:

```sh
cd minio-go
go mod tidy
S3_BUCKET=my-bucket CHECKSUM=crc32c     go run .   # fails with BadDigest
S3_BUCKET=my-bucket CHECKSUM=fullobject go run .   # succeeds
go get github.com/minio/minio-go/v7@v7.3.0 && go mod tidy && \
  S3_BUCKET=my-bucket go run .                     # still fails
```

Objects are written to the target bucket; use a scratch bucket.

## Workarounds

Client side, both verified:

* `mc pipe --checksum CRC32C-FO` — full object CRC32C, keeps integrity checking.
* Remove the `--checksum` flag entirely. `mc` only enables trailing headers
  when it is set, so no additional checksum is sent.

Note that leaving the checksum option unset in minio-go is not sufficient by
itself: with trailing headers enabled the library still adds a composite
CRC32C.

## Provenance

The test code in this repository was written by Claude (Anthropic's Claude
Code) while investigating the issue, and the results above were produced by
running it against a Tentacle gateway, a Squid gateway and AWS S3.
