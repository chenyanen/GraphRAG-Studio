-- Add summary column to chat_sessions for conversation context compression
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS summary TEXT DEFAULT '';
