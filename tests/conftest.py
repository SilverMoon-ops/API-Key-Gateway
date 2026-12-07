import os

# Settings requires secrets; give tests throwaway values before app code is imported.
os.environ.setdefault("KEY_PEPPER", "test-pepper-0123456789abcdef")
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token-0123456789")
