"""Does the gateway validate the CompleteMultipartUpload checksum at all?

Sends a correct composite value, a correct full object value, and a
deliberately wrong value. A gateway that accepts the wrong value is not
validating the header.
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
WRONG = "AAAAAA=="


def run(name, value):
    key = f"ignore-{name}"
    _, _, body = s3req.request("POST", f"{PREFIX}/{key}", {"uploads": ""},
                               {"x-amz-checksum-algorithm": "CRC32C"})
    upload_id = re.search(r"<UploadId>(.*?)</UploadId>", body).group(1)
    _, headers, _ = s3req.request(
        "PUT", f"{PREFIX}/{key}", {"partNumber": "1", "uploadId": upload_id},
        {"x-amz-checksum-crc32c": FULL_OBJECT, "content-length": str(len(DATA))}, DATA)
    etag = headers.get("etag")
    xml = ("<CompleteMultipartUpload><Part><PartNumber>1</PartNumber>"
           f"<ETag>{etag}</ETag><ChecksumCRC32C>{FULL_OBJECT}</ChecksumCRC32C>"
           "</Part></CompleteMultipartUpload>").encode()
    status, _, body = s3req.request(
        "POST", f"{PREFIX}/{key}", {"uploadId": upload_id},
        {"content-type": "application/xml", "x-amz-checksum-crc32c": value}, xml)
    code = re.search(r"<Code>(.*?)</Code>", body)
    stored = re.search(r"<ChecksumCRC32C>(.*?)</ChecksumCRC32C>", body)
    verdict = "ACCEPTED" if status == 200 else "REJECTED"
    print(f"  CompleteMPU checksum={name:<12} ({value:<10}) -> HTTP {status} "
          f"{verdict:<8} {code.group(1) if code else 'OK':<12} "
          f"stored={stored.group(1) if stored else '-'}")


def main():
    print(f"{os.environ['S3_HOST']}: {len(DATA)} bytes, 1 part")
    run("composite", COMPOSITE)
    run("full-object", FULL_OBJECT)
    run("wrong", WRONG)


if __name__ == "__main__":
    main()
