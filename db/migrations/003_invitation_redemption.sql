-- Single-use invitation redemption commits atomically with tenant and user.
CREATE TABLE used_invitations (
    nonce TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    used_at TEXT NOT NULL
);
