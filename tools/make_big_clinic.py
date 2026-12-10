"""Generate a clinic-sized SAMPLE register. The paper rows have no attached files."""
import argparse
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from register import db
from register.textnorm import roman_text, skeleton_text

PATIENTS = 20_000
VISITS = 200_000
PAPERS = 30_000
FIRST = "2024-01-15"
LAST = "2024-10-15"
BY = "SAMPLE operator"


def data(path):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Choose a new path for the SAMPLE register: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Reserve the path so two generators never populate the same file.
    path.touch(exist_ok=False)
    with closing(db.connect(path)) as con, con:
        con.executemany("INSERT INTO registry VALUES (?,?,?,?)",
                        ((f"app:{i}", f"SAMPLE-{i:05}", "app", FIRST) for i in range(1, PATIENTS + 1)))
        con.executemany("INSERT INTO patients(id,key,name,first_visit,last_visit,n_visits) VALUES (?,?,?,?,?,10)",
                        ((i, f"app:{i}", f"SAMPLE Person {i:05}", FIRST, LAST) for i in range(1, PATIENTS + 1)))
        con.executemany("INSERT INTO search(patient_id,field,display,weight,raw,skel) VALUES (?,?,?,?,?,?)",
                        ((i, field, display, 10, roman_text(display), skeleton_text(display))
                         for i in range(1, PATIENTS + 1)
                         for field, display in (("name", f"SAMPLE Person {i:05}"), ("clinic number", f"SAMPLE-{i:05}"))))
        con.executemany("INSERT INTO encounters(id,patient_key,form,date,entered_by,created_at) VALUES (?,?,?,?,?,?)",
                        ((i * 10 + m - 10, f"app:{i}", "first_visit" if m == 1 else "follow_up",
                          f"2024-{m:02}-15", BY, f"2024-{m:02}-15T09:00:00")
                         for i in range(1, PATIENTS + 1) for m in range(1, 11)))
        con.executemany("INSERT INTO entries(encounter_id,concept,value,value_num,entered_by,created_at) VALUES (?,?,?,?,?,?)",
                        ((i, concept, str(value), value if isinstance(value, int) else None, BY,
                          f"2024-{(i - 1) % 10 + 1:02}-15T09:00:00")
                         for i in range(1, VISITS + 1)
                         for concept, value in (("sbp", 105 + i % 40), ("dbp", 68 + i % 24), ("weight", 55 + i % 35),
                                                *([("name", f"SAMPLE Person {(i + 9) // 10:05}")] if i % 10 == 1 else []))))
        con.executemany("INSERT INTO observations(patient_id,date,code,value_num,unit,source_id) VALUES (?,?,?,?,?,?)",
                        (((i + 9) // 10, f"2024-{(i - 1) % 10 + 1:02}-15", code, value, unit, i)
                         for i in range(1, VISITS + 1)
                         for code, value, unit in (("sbp", 105 + i % 40, "mmHg"), ("dbp", 68 + i % 24, "mmHg"),
                                                  ("weight", 55 + i % 35, "kg"))))
        con.executemany("INSERT INTO documents(patient_key,doc_type,date_written,note,entered_by,created_at) VALUES (?,?,?,?,?,?)",
                        ((f"app:{(i - 1) % PATIENTS + 1}", "Lab report", FIRST, "SAMPLE paper metadata", BY, FIRST)
                         for i in range(1, PAPERS + 1)))
    return path


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("database", type=Path, help="new path for the SAMPLE database")
    print(data(cli.parse_args().database))
