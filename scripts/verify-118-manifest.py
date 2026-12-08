import sys,xml.etree.ElementTree as E
def projects(p):
 rows=E.parse(p).findall("project")
 d={(x.get("path",x.get("name")),x.get("name")):x.get("revision") for x in rows}
 assert len(rows)==len(d)
 return d
assert projects(sys.argv[1])==projects(sys.argv[2]),"pinned source mismatch"
