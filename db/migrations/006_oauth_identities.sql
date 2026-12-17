-- External OAuth identities are immutable provider-subject bindings. Email is
-- retained only as the last verified provider value and is never the identity key.
CREATE TABLE oauth_identities (
    provider TEXT NOT NULL CHECK (provider IN ('github')),
    subject TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    email TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_login_at TEXT NOT NULL,
    PRIMARY KEY (provider, subject),
    UNIQUE (user_id, provider)
);
CREATE INDEX idx_oauth_identities_user ON oauth_identities(user_id);
