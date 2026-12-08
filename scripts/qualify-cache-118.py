#!/usr/bin/env python3
"""Cold/warm object equivalence tests with an autoconf-style fixture.
Not a proof of kernel-wide cache correctness."""
import hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(args,cwd,env):return subprocess.check_output(args,cwd=cwd,env=env,stderr=subprocess.STDOUT,text=True)
def exercise(binary,name,reportdir):
    with tempfile.TemporaryDirectory(prefix="charon-cache-") as td:
        p=pathlib.Path(td)
        (p/"include/generated").mkdir(parents=True)
        h=p/"include/generated/autoconf.h"
        source=p/"example.c"
        source.write_text("int value(void) { return CONFIG_USED + OFFSET; }\n")
        real=shutil.which("gcc")
        assert real
        compiler=p/"gcc"
        # Two compiler wrappers with distinguishable output; same path.
        # The content check must detect a wrapper change.
        def wrapper(offset):
            compiler.write_text("#!/bin/sh\nexec "+real+" -DOFFSET="+str(offset)+" \"$@\"\n")
            compiler.chmod(0o755)
        wrapper(1)
        conf=p/"ccache.conf"
        conf.write_text("compiler_check = content\nmax_size = 128M\n")
        env={k:v for k,v in os.environ.items() if not k.startswith("CCACHE_")}
        env.update(CCACHE_DIR=str(p/"cache"),CCACHE_CONFIGPATH=str(conf),CCACHE_COMPILERCHECK="content",CCACHE_BASEDIR=str(p),CCACHE_LOGFILE=str(p/"cache.log"))
        if name=="ecs":env["CCACHE_IS_KERNEL_COMPILING"]="true"
        args=[str(compiler),"-include","include/generated/autoconf.h","-O2","-c","example.c","-o","example.o"]
        def build(cached):
            (p/"example.o").unlink(missing_ok=True)
            run(([binary] if cached else [])+args,p,env)
            return sha(p/"example.o")
        def config(used,unused):h.write_text(f"#define CONFIG_USED {used}\n#define CONFIG_UNUSED {unused}\n")
        rows=[]
        config(3,1)
        for label,change in [("cold",lambda:None),("warm",lambda:None),("unrelated_config",lambda:config(3,2)),("related_config",lambda:config(4,2)),("compiler_changed",lambda:wrapper(2))]:
            change()
            cold=build(False); cached=build(True)
            rows.append({"case":label,"uncached":cold,"cached":cached,"equal":cold==cached})
        stats=run([binary,"-s"],p,env)
        (reportdir/(name+"-stats.txt")).write_text(stats)
        if (p/"cache.log").exists():shutil.copyfile(p/"cache.log",reportdir/(name+"-cache.log"))
        return rows
if __name__=="__main__":
    standard,ecs,out=sys.argv[1:]
    p=pathlib.Path(out);p.mkdir(parents=True,exist_ok=True)
    result={name:exercise(binary,name,p) for name,binary in [("standard",standard),("ecs",ecs)]}
    (p/"equivalence.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
    assert all(row["equal"] for rows in result.values() for row in rows),"cached object differs from uncached control"
