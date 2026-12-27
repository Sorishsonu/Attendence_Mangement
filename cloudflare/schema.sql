CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY,name TEXT,salt TEXT,pw TEXT,role TEXT,usn TEXT DEFAULT '',year TEXT DEFAULT '',department TEXT DEFAULT '',semester TEXT DEFAULT '',phone TEXT DEFAULT '',email TEXT DEFAULT '',joined TEXT DEFAULT '',status TEXT DEFAULT 'Active',reporting TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS punches(id INTEGER PRIMARY KEY,member TEXT,day TEXT,session TEXT,inside TEXT,outside TEXT, UNIQUE(member,day,session));

CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT);

CREATE TABLE IF NOT EXISTS logins(token TEXT PRIMARY KEY,member TEXT,expires REAL);

CREATE TABLE IF NOT EXISTS sessions(day TEXT, session TEXT, start TEXT, end TEXT, topic TEXT, instructor TEXT, PRIMARY KEY(day,session));

CREATE TABLE IF NOT EXISTS roster(day TEXT, session TEXT, member TEXT, PRIMARY KEY(day,session,member));

CREATE TABLE IF NOT EXISTS reset_requests(member TEXT PRIMARY KEY, requested TEXT);

CREATE TABLE IF NOT EXISTS profile_photos(member TEXT PRIMARY KEY, photo BLOB NOT NULL);

CREATE TABLE IF NOT EXISTS meetings(id INTEGER PRIMARY KEY,title TEXT,day TEXT,start TEXT,end TEXT,agenda TEXT,minutes TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS meeting_punch(mid INTEGER,member TEXT,inside TEXT,outside TEXT,PRIMARY KEY(mid,member));

CREATE TABLE IF NOT EXISTS work(id INTEGER PRIMARY KEY,member TEXT,title TEXT,description TEXT,category TEXT,software TEXT,session TEXT,progress INTEGER,submitted TEXT,status TEXT DEFAULT 'Submitted',remarks TEXT DEFAULT '',reviewer TEXT DEFAULT '');

CREATE TABLE IF NOT EXISTS attachments(id INTEGER PRIMARY KEY,work INTEGER,name TEXT,data BLOB);

CREATE TABLE IF NOT EXISTS evaluations(member TEXT,skill TEXT,score INTEGER,remarks TEXT,reviewer TEXT,PRIMARY KEY(member,skill));

CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,member TEXT,actor TEXT,stamp TEXT,reason TEXT,changes TEXT);

CREATE TABLE IF NOT EXISTS corrections(id INTEGER PRIMARY KEY,member TEXT,request TEXT,stamp TEXT,status TEXT DEFAULT 'Pending');

CREATE TABLE IF NOT EXISTS meeting_roster(mid INTEGER,member TEXT,PRIMARY KEY(mid,member));

CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, member TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, stamp TEXT NOT NULL, seen INTEGER DEFAULT 0, delivery TEXT DEFAULT 'Pending');

CREATE INDEX IF NOT EXISTS notification_member ON notifications(member,seen);

INSERT OR IGNORE INTO settings(k,v) VALUES('session','001');
