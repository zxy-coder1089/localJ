"""Run the existing Code-MUE implementation in an isolated staging directory."""
import os
import time,sqlite3
from pathlib import Path
from local.tools import behavior_matrix as m

def load_codes(model,qid,samples,batch):
    if batch != 'stab10_all_v2':
        raise ValueError(batch)
    db = Path(os.environ['MCIBENCH_MATRIX_DB']).resolve()
    con = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)
    try:
        rows = con.execute('SELECT language,attempt_num,code FROM gen_codes WHERE model_name=? AND qid=? AND attempt_num BETWEEN 1 AND ? ORDER BY language,attempt_num', (model,qid,samples))
        return {(label,attempt):code for label,attempt,code in rows if code}
    finally:
        con.close()


if __name__ == "__main__":
    m.load_codes = load_codes
    m.OUT = Path(os.environ["MX"]) / "staging"
    print(time.strftime("%F %T"), flush=True)
    m.main()
    print(time.strftime("%F %T"), flush=True)
