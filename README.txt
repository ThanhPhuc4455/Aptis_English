Windows (PowerShell), trong thư mục aptis:
  python -m venv .venv
  .venv\Scripts\python -m pip install -r requirements.txt
  copy .env.example .env      (rồi mở .env đổi mật khẩu và SECRET_KEY)
  .venv\Scripts\python -m uvicorn main:app --reload
Mở http://localhost:8000 . Admin đăng nhập tên: admin, mật khẩu trong .env
Bạn bè cùng Wi-Fi: thêm --host 0.0.0.0 (bỏ --reload)
