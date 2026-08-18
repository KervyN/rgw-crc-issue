"""Checksum-type matrix for a single-part multipart upload.

For each x-amz-checksum-type sent at CreateMultipartUpload, try to complete the
upload with a composite value, a composite value with the '-N' suffix, a full
object value, and no value at all. A fresh upload is used for every cell.
"""
import os
import re

import c32c
import s3req

PREFIX = os.environ.get("S3_PREFIX", "")
SIZE = int(os.environ.get("OBJ_SIZE", "143923"))
DATA = c32c.testdata(SIZE)
FULL_OBJECT = c32c.full_object(DATA)
COMPOSITE = c32c.composite([FULL_OBJECT])


def create(key, checksum_type):
    headers = {"x-amz-checksum-algorithm": "CRC32C"}
    if checksum_type:
        headers["x-amz-checksum-type"] = checksum_type
    status, resp_headers, body = s3req.request(
        "POST", f"{PREFIX}/{key}", {"uploads": ""}, headers)
    upload_id = re.search(r"<UploadId>(.*?)</UploadId>", body)
    return (status, upload_id.group(1) if upload_id else None,
            resp_headers.get("x-amz-checksum-type"))


def upload_part(key, upload_id):
    status, headers, _ = s3req.request(
        "PUT", f"{PREFIX}/{key}", {"partNumber": "1", "uploadId": upload_id},
        {"x-amz-checksum-crc32c": FULL_OBJECT, "content-length": str(len(DATA))}, DATA)
    return status, headers.get("etag"), headers.get("x-amz-checksum-type")


def complete(key, upload_id, etag, value):
    xml = ("<CompleteMultipartUpload><Part><PartNumber>1</PartNumber>"
           f"<ETag>{etag}</ETag><ChecksumCRC32C>{FULL_OBJECT}</ChecksumCRC32C>"
           "</Part></CompleteMultipartUpload>").encode()
    headers = {"content-type": "application/xml"}
    if value:
        headers["x-amz-checksum-crc32c"] = value
    status, _, body = s3req.request(
        "POST", f"{PREFIX}/{key}", {"uploadId": upload_id}, headers, xml)
    code = re.search(r"<Code>(.*?)</Code>", body)
    ctype = re.search(r"<ChecksumType>(.*?)</ChecksumType>", body)
    stored = re.search(r"<ChecksumCRC32C>(.*?)</ChecksumCRC32C>", body)
    return (status, code.group(1) if code else "OK",
            ctype.group(1) if ctype else "-", stored.group(1) if stored else "-")


def main():
    print(f"1 part, {len(DATA)} bytes on {os.environ['S3_HOST']}")
    print(f"  full object = {FULL_OBJECT}")
    print(f"  composite   = {COMPOSITE}\n")
    variants = [("composite", COMPOSITE),
                ("composite-suffixed", f"{COMPOSITE}-1"),
                ("full-object", FULL_OBJECT),
                ("omitted", None)]
    for checksum_type in [None, "COMPOSITE", "FULL_OBJECT"]:
        print(f"=== CreateMPU x-amz-checksum-type: {checksum_type or '(absent)'} ===")
        for index, (name, value) in enumerate(variants):
            key = f"matrix-{checksum_type or 'none'}-{index}"
            status, upload_id, resp_type = create(key, checksum_type)
            if not upload_id:
                print(f"  create failed HTTP {status}")
                continue
            part_status, etag, part_type = upload_part(key, upload_id)
            if index == 0:
                print(f"  create HTTP {status} "
                      f"response x-amz-checksum-type={resp_type or '(absent)'}")
                print(f"  UploadPart HTTP {part_status} "
                      f"response x-amz-checksum-type={part_type or '(absent)'}")
            status, code, ctype, stored = complete(key, upload_id, etag, value)
            verdict = "OK  " if status == 200 else "FAIL"
            print(f"  Complete[{name:<19}={str(value):<12}] -> HTTP {status} "
                  f"{verdict} {code:<12} type={ctype} stored={stored}")
        print()


if __name__ == "__main__":
    main()
