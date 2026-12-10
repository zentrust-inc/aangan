CREATE TABLE encounters(id INTEGER PRIMARY KEY, patient_key TEXT NOT NULL, form TEXT NOT NULL, date TEXT NOT NULL, entered_by TEXT, created_at TEXT NOT NULL, voided INTEGER NOT NULL DEFAULT 0, void_reason TEXT);
INSERT INTO encounters VALUES(1,'sample','first_visit','2026-01-01','Sample Doctor','2026-01-01',0,NULL);
CREATE TABLE dict_versions(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,key TEXT NOT NULL,version INTEGER NOT NULL,data TEXT NOT NULL,saved_by TEXT NOT NULL,saved_at TEXT NOT NULL,note TEXT,UNIQUE(kind,key,version));
INSERT INTO dict_versions VALUES(1,'form','first_visit',1,'{}','Sample Doctor','2026-01-01','SAMPLE');
CREATE TABLE clinic_audit(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,user_id INTEGER,actor TEXT NOT NULL,action TEXT NOT NULL,record_key TEXT NOT NULL,detail TEXT);
INSERT INTO clinic_audit VALUES(1,'2026-01-01',NULL,'Sample Doctor','sample.created','1','SAMPLE');
