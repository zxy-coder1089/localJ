import subprocess,json,datetime,os
from pathlib import Path
root=Path('D:\\MCIBench-main')
job=Path('D:\\MCIBench-main\\local\\docs\\reviews\\20261010-followup\\model-job-20261011-134642.json')
command=['C:\\Users\\33740\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe', '-B', '-X', 'utf8', '-u', '-m', 'local.dashboard.scripts.judge_all_models', '--all', '--max_workers', '2']
record={'command':command,'wrapper_pid':os.getpid(),'started':datetime.datetime.now().isoformat(),'status':'running','log':'D:\\MCIBench-main\\local\\docs\\reviews\\20261010-followup\\model-job-20261011-134642.log'}
with open('D:\\MCIBench-main\\local\\docs\\reviews\\20261010-followup\\model-job-20261011-134642.log','w',encoding='utf8') as stream:
    child=subprocess.Popen(command,cwd=root,stdout=stream,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    record['pid']=child.pid
    job.write_text(json.dumps(record,indent=2),encoding='utf8')
    record['exit_code']=child.wait()
record['status']='completed' if record['exit_code']==0 else 'failed'
record['finished']=datetime.datetime.now().isoformat()
job.write_text(json.dumps(record,indent=2),encoding='utf8')
