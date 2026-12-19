# ITM Student Hub - Backend + Database

## Chalane ka tareeka (koi install nahi, sirf Python 3.8+)
    python server.py
Browser: http://localhost:8000   |   Phone (same WiFi): http://<laptop-ka-IP>:8000

## Files
- server.py         -> backend (REST API) + SQLite database (hub.db auto-create)
- static/index.html -> app (API se connected)
- uploads/          -> students ki shared files (auto-create)

## Features
Login/signup, MIS/LMS connect, timetable (edit/reset), settings,
Notes & PYQ sharing (upload, search, helpful, download, delete own),
Grade calculator (RGPV 10-point, SGPA, CGPA, target SGPA, semester save),
Attendance calculator, personal To-do (due soon home par dikhta hai),
Security: login lock (5 galat try = 5 min), session 30 din, password change,
sign out all devices, account delete.

## RGPV grade scale (app me GR table, index.html me edit kar sakte ho)
A+ 91-100:10 | A 81-90:9 | B+ 71-80:8 | B 61-70:7 | C+ 51-60:6 | C 41-50:5 | D 35-40:4 | F <35:0
Percentage = (CGPA - 0.5) x 10   (RGPV ke notice/marksheet se ek baar verify kar lena)

## Tables
users, sessions, settings, portals, attendance, timetable, courses, tasks, notices,
lockouts, notes, note_helpful, grades, todos

## Demo reset
hub.db aur uploads/ folder delete karo, server dobara chalao.
