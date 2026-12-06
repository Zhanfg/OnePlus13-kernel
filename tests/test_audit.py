#!/usr/bin/env python3
import pathlib, re, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Gates(unittest.TestCase):
    def test_lock(self):
        values=dict(line.split('=',1) for line in (ROOT/'upstream.lock').read_text().splitlines() if line and not line.startswith('#'))
        for key in ['CANDIDATE','ACK_OLD','ACK_NEW','ACK_MAIN','OEM_BASE','OEM_NEW']:
            self.assertRegex(values[key],r'^[0-9a-f]{40}$')
        for key in ['CANDIDATE_REPO','ACK_REPO','OEM_REPO']:
            self.assertTrue(values[key].startswith('https://'))
    def test_shell_syntax(self):
        subprocess.run(['bash','-n',str(ROOT/'scripts/audit-lts.sh')],check=True)
    def test_conflict_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            p=pathlib.Path(temp)
            def git(*args, check=True):
                return subprocess.run(['git','-C',temp,*args],check=check,capture_output=True,text=True)
            git('init','-q'); git('config','user.name','test'); git('config','user.email','test@example.invalid')
            f=p/'fixture'; f.write_text('base\n'); git('add','fixture'); git('commit','-qm','base')
            old=git('rev-parse','HEAD').stdout.strip()
            f.write_text('upstream\n'); git('commit','-qam','upstream')
            patch=git('diff','--binary','--full-index',old,'HEAD').stdout
            (p/'delta.patch').write_text(patch)
            git('checkout','--detach',old); f.write_text('vendor\n'); git('commit','-qam','vendor')
            result=git('apply','--3way','--index',str(p/'delta.patch'),check=False)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('fixture',git('diff','--name-only','--diff-filter=U').stdout)
if __name__=='__main__': unittest.main()
