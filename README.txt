PeerMark LMS
============
A peer review based Learning Management System
Built with Python Flask + SQLite

HOW TO RUN:
-----------
1. Install dependencies:
   pip install -r requirements.txt

2. Run the app:
   python app.py

3. Open browser:
   http://127.0.0.1:5000

REGISTER ACCOUNTS IN THIS ORDER:
----------------------------------
1. Admin       — manages users and reports
2. Faculty     — reviews reports after peer review
3. HOD         — gives final approval
4. Peer Reviewer (at least 2) — reviews student reports
5. Student     — submits project reports

FLOW:
-----
Student submits → 2 Peers review → Faculty reviews → HOD approves