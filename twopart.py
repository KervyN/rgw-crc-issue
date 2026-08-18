"""Same question as matrix.py, but with two parts, so the composite value is a
checksum over two part digests rather than one."""
import os
import re

import c32c
import s3req

PREFIX = os.environ.get("S3_PREFIX", "")
PART1 = c32c.testdata(5 * 1024 * 1024)
PART2 = c32c.testdata(1 * 1024 * 1024, seed=40503, shift=7)
FULL_OBJECT = c32c.full_object(PART1 + PART2)
DIGESTS = [c32c.full_object(PART1), c32c.full_object(PART2)]
COMPOSITE = c32c.composite(DIGESTS)


def run(checksum_type):
    key = f"twopart-{checksum_type or 'none'}"
    headers = {"x-amz-checksum-algorithm": "CRC32C"}
    if checksum_type:
        headers["x-amz-checksum-type"] = checksum_type
    _, _, body = s3req.request("POST", f"{PREFIX}/{key}", {"uploads": ""}, headers)
    upload_id = re.search(r"<UploadId>(.*?)</UploadId>", body).group(1)
    etags = []
    for number, (part, digest) in enumerate(zip([PART1, PART2], DIGESTS), start=1):
        _, resp_headers, _ = s3req.request(
            "PUT", f"{PREFIX}/{key}", {"partNumber": str(number), "uploadId": upload_id},
            {"x-amz-checksum-crc32c": digest, "content-length": str(len(part))}, part)
        etags.append(resp_headers.get("etag"))
    print(f"=== checksum-type: {checksum_type or '(absent)'} ===")
    parts_xml = "".join(
        f"<Part><PartNumber>{n}</PartNumber><ETag>{e}</ETag>"
        f"<ChecksumCRC32C>{d}</ChecksumCRC32C></Part>"
        for n, (e, d) in enumerate(zip(etags, DIGESTS), start=1))
    xml = f"<CompleteMultipartUpload>{parts_xml}</CompleteMultipartUpload>".encode()
    for name, value in [("composite", COMPOSITE), ("composite-suffixed", f"{COMPOSITE}-2"),
                        ("full-object", FULL_OBJECT)]:
        status, _, body = s3req.request(
            "POST", f"{PREFIX}/{key}", {"uploadId": upload_id},
            {"content-type": "application/xml", "x-amz-checksum-crc32c": value}, xml)
        code = re.search(r"<Code>(.*?)</Code>", body)
        ctype = re.search(r"<ChecksumType>(.*?)</ChecksumType>", body)
        verdict = "OK  " if status == 200 else "FAIL"
        print(f"  Complete[{name:<19}={value:<12}] -> HTTP {status} {verdict} "
              f"{code.group(1) if code else 'OK':<12} "
              f"type={ctype.group(1) if ctype else '-'}")
        if status == 200:
            print("    (upload completed; later rows in this block would reuse a "
                  "finished upload, so they are not meaningful)")
            break
    print()


def main():
    print(f"2 parts ({len(PART1)}+{len(PART2)} bytes) on {os.environ['S3_HOST']}")
    print(f"  full object = {FULL_OBJECT}")
    print(f"  composite   = {COMPOSITE}-2\n")
    for checksum_type in [None, "COMPOSITE", "FULL_OBJECT"]:
        run(checksum_type)


if __name__ == "__main__":
    main()
