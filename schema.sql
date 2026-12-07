CREATE TABLE IF NOT EXISTS pools (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS participants (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    pool_id TEXT NOT NULL,
    name TEXT NOT NULL,
    details TEXT,
    matched_participant_id TEXT,

    FOREIGN KEY (pool_id) REFERENCES pools (id)
        ON DELETE CASCADE
        ON UPDATE NO ACTION,

    FOREIGN KEY (matched_participant_id) REFERENCES participants (id)
        ON DELETE NO ACTION
        ON UPDATE NO ACTION,

    UNIQUE (pool_id, name)
);

CREATE INDEX pool_participants ON participants (pool_id);