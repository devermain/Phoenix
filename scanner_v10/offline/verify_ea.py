"""Compile the actual EA logic against a mock broker. Requires MSVC or a C++17 compiler."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os,sys,subprocess,shutil
root=Path(__file__).resolve().parent
src=root.parent
sys.path.insert(0,str(src))

def wire():
    """Pass a synthetic Python output through the same parser used by the EA."""
    import demo10 as demo
    from contextlib import closing
    from dataclasses import replace
    from test_monitor import snapshot
    with TemporaryDirectory() as d, closing(demo.open_state(Path(d))) as db:
        for n in (124,125):
            f=replace(snapshot(n,symbol='US100.F'),server=demo.SERVER,offset=10800)
            status,events=demo.accept(db,f,f.written,demo.RULES,server=demo.SERVER)
        intent=demo.build(db,events[0],f,f.written)
        a=demo.Adviser("17918984859100","DEMO",int(f.written.timestamp()))
        demo.publish(Path(d),intent,a,"DEMO",f.written)
        message=(Path(d)/'US100.F.txt').read_text(encoding='ascii')
        if message!='ICT10|17918984859100|DEMO|HFMarketsGlobal-Demo|US100.F|1791898500|10800|1|20042|20018|20064|20078|0|END':
            raise ValueError('Unexpected Python wire format.')
        return message

def build():
    code=(src/'ICT10Demo.mq5').read_text(encoding='utf-8')
    # Replace MQL properties and the two MQL-specific dynamic array declarations only.
    code='\n'.join(x for x in code.splitlines() if not x.startswith('#property'))
    code=code.replace('string a[];','std::vector<string> a;').replace('MqlRates rates[];','MqlRates rates[2];')
    return '#include "fake_mt5.hpp"\n'+code+'\nconst string WIRE="'+wire()+'";\n#include "broker_cases.hpp"\n'

def main():
    with TemporaryDirectory() as d:
        dest=Path(d)
        (dest/'logic.cpp').write_text(build(),encoding='utf-8')
        for name in ['fake_mt5.hpp','broker_cases.hpp']:
            shutil.copyfile(root/name,dest/name)
        shutil.copyfile(src/'ICT10Rules.mqh',dest/'ICT10Rules.mqh')
        env=os.environ.copy()
        if sys.platform=='win32':
            exe=dest/'logic.exe'
            tools=sorted(Path(os.environ["ProgramFiles"]).glob('Microsoft Visual Studio/*/*/VC/Tools/MSVC/*'))
            sdk=Path(os.environ['ProgramFiles(x86)'])/'Windows Kits/10'
            ver=sorted((sdk/'Include').glob('10.*'))[-1].name
            tool=tools[-1]
            cl=tool/'bin/Hostx64/x64/cl.exe'
            env["INCLUDE"]=os.pathsep.join(map(str,[tool/'include']+[sdk/'Include'/ver/v for v in ['ucrt','shared','um']]))
            env["LIB"]=os.pathsep.join(map(str,[tool/'lib/x64']+[sdk/'Lib'/ver/v/'x64' for v in ['ucrt','um']]))
            command=[str(cl),'/nologo','/std:c++17','/EHsc','/utf-8','/W3','/D_CRT_SECURE_NO_WARNINGS','logic.cpp']
        else:
            exe=dest/'logic'
            command=[os.environ.get('CXX','c++'),'-std=c++17','logic.cpp','-o',str(exe)]
        subprocess.run(command,cwd=d,env=env,check=True)
        subprocess.run([str(exe)],cwd=d,check=True)

if __name__=='__main__':
    main()
