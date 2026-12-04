# 阶段 P 画像冻结记录 v1

| 项目 | 核验结果 |
| --- | --- |
| 冻结文件 | `画像/画像库-v1.sqlite3` |
| 输入文件 | `画像/备份/画像库-P4回传.sqlite3` |
| 冻结文件字节数 | 516096 |
| v1 SHA-256 | `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43` |
| 输入 SHA-256 | `eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43` |
| 冻结完成时间（北京时间） | `2026-11-30T22:48:20+08:00` |
| Windows 只读属性 | 已设置并复核 |
| SQLite 伴随文件 | 输入与 v1 各 0 个 |

后续使用这个独立文件作为冻结基准。画像纠正按阶段 D 的流程由被测队员逐条批准。覆盖报告、交付说明和本记录通过同一 v1 SHA-256 关联。[覆盖报告](阶段P-画像覆盖报告.md) · [交付说明](阶段P-交付说明.md)

## 首次冻结命令

在项目根目录确认 P5 统计一致、v1 路径和冻结记录均不存在后，运行了以下命令。`xb` 保护同名文件。复验现有快照时，使用交付说明中的散列和只读属性核对命令。

```powershell
@'
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
from pathlib import Path
import stat

source = Path("画像/备份/画像库-P4回传.sqlite3")
snapshot = Path("画像/画像库-v1.sqlite3")
expected = "eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43"
expected_size = 516096
def sidecars(path):
    return sum(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal"))

payload = source.read_bytes()
source_before = sha256(payload).hexdigest()
source_sidecars = sidecars(source)
snapshot_sidecars = sidecars(snapshot)
if len(payload) != expected_size or source_before != expected or source_sidecars or snapshot_sidecars:
    print(f"input_bytes={len(payload)} input_sha256={source_before}")
    print(f"input_sidecars={source_sidecars} v1_sidecars={snapshot_sidecars}")
    raise SystemExit("冻结前核对失败")

with snapshot.open("xb") as stream:
    stream.write(payload)
    stream.flush()
    os.fsync(stream.fileno())

source_hash = sha256(source.read_bytes()).hexdigest()
snapshot_hash = sha256(snapshot.read_bytes()).hexdigest()
snapshot_bytes = snapshot.stat().st_size
source_sidecars = sidecars(source)
snapshot_sidecars = sidecars(snapshot)
print(f"input_sha256={source_hash}")
print(f"v1_sha256={snapshot_hash}")
print(f"v1_bytes={snapshot_bytes}")
print(f"input_sidecars={source_sidecars} v1_sidecars={snapshot_sidecars}")
if source_hash != expected or snapshot_hash != expected or snapshot_bytes != expected_size or source_sidecars or snapshot_sidecars:
    raise SystemExit("复制后核对失败")

os.chmod(snapshot, stat.S_IREAD)
readonly = bool(snapshot.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
print(f"v1_readonly={readonly}")
if not readonly:
    raise SystemExit("只读属性核对失败")
beijing = timezone(timedelta(hours=8))
print("frozen_at=" + datetime.now(beijing).isoformat(timespec="seconds"))
'@ | & '.\原型\.venv\Scripts\python.exe' -B -X utf8 -
```

实际输出如下。

```text
input_sha256=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43
v1_sha256=eaef7bf265e545026eab31895de90427a362415c06960f4f0d335c45feb00e43
v1_bytes=516096
input_sidecars=0 v1_sidecars=0
v1_readonly=True
frozen_at=2026-11-30T22:48:20+08:00
```
