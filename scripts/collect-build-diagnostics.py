#!/usr/bin/env python3
"""Bounded, always-on diagnostics; no environment or credentials dump."""
import os,sys,re,json, pathlib,html
root=pathlib.Path(sys.argv[1]); root.mkdir(parents=True,exist_ok=True)
errors=[]
for name in ("config.log","savedefconfig.log","build.log","install.log","sync.log"):
 p=root/name
 if p.exists():
  with p.open(errors="replace") as f:
   for n,line in enumerate(f,1):
    if re.search(r"error:|fatal error:|undefined reference|No rule to make|savedefconfig does not match|AssertionError|No space left",line,re.I) and len(errors)<100:
     errors.append({"file":name,"line":n,"message":line.strip()[:500]})
stage=(root/"exit.tsv").read_text().strip().split("\t") if (root/"exit.tsv").exists() else []
report={"mode":os.environ.get("CHARON_MODE","full"),"phase":stage[0] if stage else "unknown","exit_code":stage[1] if len(stage)>1 else "unknown","elapsed_seconds":stage[2] if len(stage)>2 else "unknown","errors":errors,"evidence":sorted(p.name for p in root.iterdir() if p.is_file())}
(root/"diagnostics.json").write_text(json.dumps(report,indent=2)+"\n")
summary=["## Charon build diagnostics",f"- Mode: {report['mode']}",f"- Last stage: {report['phase']}",f"- Exit: {report['exit_code']}",f"- Elapsed: {report['elapsed_seconds']} seconds",f"- Matched error lines: {len(errors)}","- Device acceptance: NOT VERIFIED"]
if errors:
 summary+=["","### First errors"]+[f"- {x['file']}:{x['line']} — "+html.escape(x['message']) for x in errors[:10]]
summary+=["","### Evidence"]+["- "+n for n in report["evidence"]]
s="\n".join(summary)+"\n"
(root/"summary.md").write_text(s)
if os.environ.get("GITHUB_STEP_SUMMARY"):
 with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write(s)
