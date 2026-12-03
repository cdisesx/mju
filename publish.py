#!/usr/bin/env python3
"""一键发布：把本技能包同步到已安装位置（默认 mju）。

只做「源 → 目标」的逐文件覆盖，**不删除**目标独有文件（例如容器卡 SKILL.md），
因此可以在目标目录里保留自己的入口卡而不被冲掉。

用法：
    python publish.py                 # 发布到默认目标
    python publish.py --check         # 只比对，不写（CI/发布前自检）
    python publish.py --target <dir>  # 指定目标
    python publish.py --test          # 发布后在目标目录跑一次回归

默认目标可用环境变量 MJU_TARGET 覆盖；未设置时落到用户目录下的 ~/.agents/skills/mju。
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_TARGET = Path(os.environ.get("MJU_TARGET") or Path.home() / ".agents" / "skills" / "mju")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", ".idea", ".vscode"}
# 任意目录都不发布的系统/本机文件
SKIP_FILES = {".DS_Store", "Thumbs.db", ".local-markers.json"}
# 仅仓库根的版本库配置不发布；templates/ 内的同名文件是给新项目的模板，必须随包分发
SKIP_ROOT_FILES = {".gitignore", ".gitattributes"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        root = Path(dirpath)
        for name in sorted(filenames):
            if name in SKIP_FILES:
                continue
            full = root / name
            rel = full.relative_to(base)
            if rel.parent == Path(".") and name in SKIP_ROOT_FILES:
                continue
            yield rel, full


def main() -> int:
    ap = argparse.ArgumentParser(description="发布技能包到已安装位置")
    ap.add_argument("--target", default=str(DEFAULT_TARGET))
    ap.add_argument("--check", action="store_true", help="只比对，不写盘")
    ap.add_argument("--test", action="store_true", help="发布后在目标目录跑回归")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    target = Path(args.target)
    if not target.exists():
        print(f"目标不存在：{target}")
        return 2
    if target.resolve() == ROOT.resolve():
        print("源与目标是同一目录，拒绝执行")
        return 2

    added, updated, same, failed = [], [], [], []
    for rel, src in walk(ROOT):
        dst = target / rel
        try:
            if not dst.exists():
                added.append(rel)
                if not args.check:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
            elif digest(src) != digest(dst):
                updated.append(rel)
                if not args.check:
                    shutil.copy2(src, dst)
            else:
                same.append(rel)
        except OSError as exc:
            failed.append((rel, str(exc)))

    if not args.check:
        drift = []
        for rel, src in walk(ROOT):
            dst = target / rel
            if not dst.exists() or digest(src) != digest(dst):
                drift.append(str(rel))
        if drift:
            print("发布后校验失败，仍不一致：")
            for item in drift[:10]:
                print("  -", item)
            return 1

    if not args.quiet:
        mode = "比对" if args.check else "发布"
        print(f"{mode}完成：{ROOT}  ->  {target}")
        print(f"  新增 {len(added)}｜更新 {len(updated)}｜未变 {len(same)}｜失败 {len(failed)}")
        for rel in (added + updated)[:20]:
            print("  *", rel)
        if len(added) + len(updated) > 20:
            print(f"  … 另有 {len(added) + len(updated) - 20} 个")
    if failed:
        for rel, err in failed:
            print(f"  失败 {rel}: {err}")
        return 1

    if args.test and not args.check:
        print("在目标目录跑回归 …")
        code = subprocess.call([sys.executable, str(target / "tests" / "run_tests.py")],
                               cwd=str(target))
        print("回归通过" if code == 0 else f"回归失败（exit {code}）")
        return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
