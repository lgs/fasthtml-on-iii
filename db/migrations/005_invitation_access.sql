-- Existing requests were for sandbox invitations only.
ALTER TABLE invitation_requests ADD COLUMN sandbox_access INTEGER NOT NULL DEFAULT 1 CHECK (sandbox_access IN (0,1));
ALTER TABLE invitation_requests ADD COLUMN repository_access INTEGER NOT NULL DEFAULT 0 CHECK (repository_access IN (0,1));
