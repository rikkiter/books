"""Initial immutable PostgreSQL schema."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE users (
provider VARCHAR(20) NOT NULL,
provider_user_id VARCHAR(255) NOT NULL,
display_name VARCHAR(200) NOT NULL,
role VARCHAR(10) NOT NULL,
created_at TIMESTAMP WITH TIME ZONE NOT NULL,
id UUID NOT NULL,
CONSTRAINT pk_users PRIMARY KEY (id),
CONSTRAINT uq_users_provider UNIQUE (provider, provider_user_id),
CONSTRAINT ck_users_role CHECK (role IN ('user', 'admin'))
)
    """)
    op.execute("""
CREATE TABLE idempotency (
user_id UUID NOT NULL,
scope VARCHAR(255) NOT NULL,
key UUID NOT NULL,
request_hash VARCHAR(64) NOT NULL,
response JSONB NOT NULL,
expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
CONSTRAINT pk_idempotency PRIMARY KEY (user_id, scope, key),
CONSTRAINT fk_idempotency_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
)
    """)
    op.execute("""
CREATE INDEX ix_idempotency_expires_at ON idempotency (expires_at)
    """)
    op.execute("""
CREATE TABLE images (
owner_id UUID NOT NULL,
purpose VARCHAR(20) NOT NULL,
object_key VARCHAR(255) NOT NULL,
media_type VARCHAR(30) NOT NULL,
size_bytes INTEGER NOT NULL,
uploaded_at TIMESTAMP WITH TIME ZONE NOT NULL,
id UUID NOT NULL,
CONSTRAINT pk_images PRIMARY KEY (id),
CONSTRAINT ck_images_purpose CHECK (purpose IN ('book_photo', 'point_photo',
'shelf_photo')),
CONSTRAINT ck_images_media CHECK (media_type IN ('image/jpeg', 'image/png',
'image/webp')),
CONSTRAINT ck_images_size CHECK (size_bytes BETWEEN 1 AND 10485760),
CONSTRAINT fk_images_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id),
CONSTRAINT uq_images_object_key UNIQUE (object_key)
)
    """)
    op.execute("""
CREATE INDEX ix_images_owner_id ON images (owner_id)
    """)
    op.execute("""
CREATE TABLE sessions (
user_id UUID NOT NULL,
created_at TIMESTAMP WITH TIME ZONE NOT NULL,
revoked_at TIMESTAMP WITH TIME ZONE,
id UUID NOT NULL,
CONSTRAINT pk_sessions PRIMARY KEY (id),
CONSTRAINT fk_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
)
    """)
    op.execute("""
CREATE INDEX ix_sessions_user_id ON sessions (user_id)
    """)
    op.execute("""
CREATE TABLE access_tokens (
digest VARCHAR(64) NOT NULL,
session_id UUID NOT NULL,
expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
CONSTRAINT pk_access_tokens PRIMARY KEY (digest),
CONSTRAINT fk_access_tokens_session_id_sessions FOREIGN KEY(session_id) REFERENCES
sessions (id)
)
    """)
    op.execute("""
CREATE INDEX ix_access_tokens_expires_at ON access_tokens (expires_at)
    """)
    op.execute("""
CREATE INDEX ix_access_tokens_session_id ON access_tokens (session_id)
    """)
    op.execute("""
CREATE TABLE books (
title VARCHAR(500) NOT NULL,
author VARCHAR(300) NOT NULL,
photo_id UUID NOT NULL,
deleted_at TIMESTAMP WITH TIME ZONE,
id UUID NOT NULL,
version INTEGER NOT NULL,
created_at TIMESTAMP WITH TIME ZONE NOT NULL,
updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
CONSTRAINT pk_books PRIMARY KEY (id),
CONSTRAINT ck_books_version CHECK (version >= 1),
CONSTRAINT fk_books_photo_id_images FOREIGN KEY(photo_id) REFERENCES images (id)
)
    """)
    op.execute("""
CREATE INDEX ix_books_created_id ON books (created_at, id)
    """)
    op.execute("""
CREATE INDEX ix_books_photo_id ON books (photo_id)
    """)
    op.execute("""
CREATE TABLE points (
name VARCHAR(200) NOT NULL,
address VARCHAR(500) NOT NULL,
location_description VARCHAR(1000) NOT NULL,
opening_hours VARCHAR(1000) NOT NULL,
status VARCHAR(30) NOT NULL,
landmark VARCHAR(1000),
photo_id UUID,
id UUID NOT NULL,
version INTEGER NOT NULL,
created_at TIMESTAMP WITH TIME ZONE NOT NULL,
updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
CONSTRAINT pk_points PRIMARY KEY (id),
CONSTRAINT ck_points_version CHECK (version >= 1),
CONSTRAINT ck_points_status CHECK (status IN ('active', 'temporarily_closed')),
CONSTRAINT ck_points_landmark_or_photo CHECK (landmark IS NOT NULL OR photo_id IS NOT
NULL),
CONSTRAINT fk_points_photo_id_images FOREIGN KEY(photo_id) REFERENCES images (id)
)
    """)
    op.execute("""
CREATE INDEX ix_points_created_id ON points (created_at, id)
    """)
    op.execute("""
CREATE INDEX ix_points_photo_id ON points (photo_id)
    """)
    op.execute("""
CREATE TABLE refresh_tokens (
digest VARCHAR(64) NOT NULL,
session_id UUID NOT NULL,
expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
used_at TIMESTAMP WITH TIME ZONE,
CONSTRAINT pk_refresh_tokens PRIMARY KEY (digest),
CONSTRAINT fk_refresh_tokens_session_id_sessions FOREIGN KEY(session_id) REFERENCES
sessions (id)
)
    """)
    op.execute("""
CREATE INDEX ix_refresh_tokens_expires_at ON refresh_tokens (expires_at)
    """)
    op.execute("""
CREATE INDEX ix_refresh_tokens_session_id ON refresh_tokens (session_id)
    """)
    op.execute("""
CREATE TABLE inventory (
point_id UUID NOT NULL,
book_id UUID NOT NULL,
quantity INTEGER NOT NULL,
version INTEGER NOT NULL,
last_verified_at TIMESTAMP WITH TIME ZONE NOT NULL,
CONSTRAINT pk_inventory PRIMARY KEY (point_id, book_id),
CONSTRAINT ck_inventory_quantity CHECK (quantity >= 0),
CONSTRAINT ck_inventory_version CHECK (version >= 1),
CONSTRAINT fk_inventory_point_id_points FOREIGN KEY(point_id) REFERENCES points (id),
CONSTRAINT fk_inventory_book_id_books FOREIGN KEY(book_id) REFERENCES books (id)
)
    """)
    op.execute("""
CREATE INDEX ix_inventory_book_point ON inventory (book_id, point_id)
    """)
    op.execute("""
CREATE TABLE reports (
version INTEGER NOT NULL,
status VARCHAR(10) NOT NULL,
type VARCHAR(20) NOT NULL,
submitted_by UUID NOT NULL,
submitted_at TIMESTAMP WITH TIME ZONE NOT NULL,
point_id UUID,
book_id UUID,
submission JSONB NOT NULL,
book_snapshot JSONB,
point_snapshot JSONB,
resolution JSONB,
id UUID NOT NULL,
CONSTRAINT pk_reports PRIMARY KEY (id),
CONSTRAINT ck_reports_version CHECK (version >= 1),
CONSTRAINT ck_reports_status CHECK (status IN ('pending', 'processed')),
CONSTRAINT ck_reports_type CHECK (type IN
('book_taken','book_brought','book_missing','new_book','shelf_photo')),
CONSTRAINT ck_reports_resolution CHECK ((status = 'pending') = (resolution IS NULL)),
CONSTRAINT fk_reports_submitted_by_users FOREIGN KEY(submitted_by) REFERENCES users
(id),
CONSTRAINT fk_reports_point_id_points FOREIGN KEY(point_id) REFERENCES points (id),
CONSTRAINT fk_reports_book_id_books FOREIGN KEY(book_id) REFERENCES books (id)
)
    """)
    op.execute("""
CREATE INDEX ix_reports_absence ON reports (point_id, book_id, status, type)
    """)
    op.execute("""
CREATE INDEX ix_reports_order ON reports (status, submitted_at, id)
    """)


def downgrade() -> None:
    op.drop_table("reports")
    op.drop_table("inventory")
    op.drop_table("refresh_tokens")
    op.drop_table("points")
    op.drop_table("books")
    op.drop_table("access_tokens")
    op.drop_table("sessions")
    op.drop_table("images")
    op.drop_table("idempotency")
    op.drop_table("users")
