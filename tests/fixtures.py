"""A small made-up clinic for tests. No real patient data anywhere: every name and number here is invented.

The patients are typed in the way a clinic types them: a first visit, then lab reports, through Aangan's own saving
code (entries.save), so the tests cover the same path the screens use.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from register import db as dbm  # noqa: E402
from register import entries  # noqa: E402

WHO = "Test Nurse"

PATIENTS = {
    "sita": {"first": ("2021-03-02", {"name": "Sita Maharjan", "mobile": "9800000011", "sex": "Female",
                                     "address_text": "Kalimati", "profession": "Teacher",
                                     "referred_by": "Ramesh Thapa", "accompanied_by": "Hari Maharjan (son)",
                                     "family_history": "Mother: sugar", "weight": 61.5}),
             "labs": [("2021-03-02", {"lab_name": "Test Lab", "hba1c": 8.1, "glucose": 170, "creatinine": 0.8}),
                      ("2022-03-09", {"lab_name": "Test Lab", "hba1c": 7.2, "glucose": 140, "creatinine": 0.82})]},
    "bikram": {"first": ("2020-01-05", {"name": "Bikram Shresta", "mobile": "9800000022", "sex": "Male",
                                       "address_text": "Gongabu", "referred_by": "Self", "accompanied_by": "wife"}),
               "labs": [("2020-01-05", {"hba1c": 9.4, "tsh": 5.2}), ("2021-01-09", {"hba1c": 7.0})]},
    "bikram2": {"first": ("2019-06-01", {"name": "Bikram Shrestha", "mobile": "9800000033", "sex": "Male",
                                        "address_text": "Patan"}),
                "labs": [("2019-06-01", {"hba1c": 6.0})]},
    "kamala": {"first": ("2023-08-08", {"name": "Kamala Tuladar", "sex": "Female", "address_text": "Bhaktapur",
                                       "accompanied_by": "daughter Rita"}),
               "labs": [("2023-08-08", {"hba1c": 6.8, "creatinine": 1.4})]},
}


def seed_clinic(dbp: str) -> dict:
    """Make the register at dbp with the made-up patients. Returns {short name: patients row as a dict}."""
    con = dbm.connect(dbp)
    out = {}
    for short, spec in PATIENTS.items():
        date, values = spec["first"]
        res = entries.save(con, {"form": "first_visit", "date": date, "entered_by": WHO, "values": values})
        assert not res.get("errors"), res
        for d, vals in spec["labs"]:
            r = entries.save(con, {"form": "lab_report", "date": d, "entered_by": WHO, "patient_key": res["patient_key"],
                                   "values": vals})
            assert not r.get("errors"), r
        out[short] = dict(con.execute("SELECT * FROM patients WHERE key=?", (res["patient_key"],)).fetchone())
    con.close()
    return out


def make_jpg(path: str) -> str:
    # smallest valid JPEG (1x1 grey pixel)
    data = bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720"
        "222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405"
        "060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282"
        "090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495"
        "969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008"
        "010100003f00fbd3ffd9")
    with open(path, "wb") as f:
        f.write(data)
    return path
