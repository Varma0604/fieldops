"""Build a repeatable S3 bundle from a narrow list of application files."""
import gzip
import tarfile
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[1]
paths = [
    "api/app/*.py", "api/tools/*.py", "api/requirements.txt", "api/Dockerfile",
    "dashboard/package*.json", "dashboard/tsconfig.json", "dashboard/next.config.mjs",
    "dashboard/next-env.d.ts", "dashboard/Dockerfile", "dashboard/app/*.tsx",
    "dashboard/app/*.css", "dashboard/components/*.tsx", "docker-compose.yml",
    "docs/tenants/*-mapping.yaml", "scripts/init-local.sh",
]
with gzip.GzipFile(here / "fieldops.tgz", "wb", mtime=0) as archive:
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for pattern in paths:
            files = sorted(root.glob(pattern))
            if not files:
                raise FileNotFoundError(pattern)
            for path in files:
                if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
                    raise ValueError(path)
                info = tar.gettarinfo(str(path), arcname=str(path.relative_to(root)))
                info.mtime = info.uid = info.gid = 0
                info.uname = info.gname = ""
                with path.open("rb") as f:
                    tar.addfile(info, f)
