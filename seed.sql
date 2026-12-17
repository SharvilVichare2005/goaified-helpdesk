CREATE TABLE IF NOT EXISTS employees(id text PRIMARY KEY, days int, department text);
INSERT INTO employees VALUES ('E102',12,'Engineering'),('E103',7,'Sales') ON CONFLICT DO NOTHING;
