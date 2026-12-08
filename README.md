\# InfraWatch – IT Infrastructure Monitoring and Helpdesk Management System



\## Project Overview



InfraWatch is a Flask-based web application designed to monitor IT infrastructure, manage devices, track system alerts, and handle IT support tickets through a centralized dashboard.



It helps IT support teams monitor device availability and manage helpdesk activities efficiently.



\## Technologies Used



\- Python

\- Flask

\- SQLite

\- HTML

\- CSS

\- JavaScript

\- Chart.js

\- APScheduler



\## Key Features



\### 1. Dashboard

\- Overview of infrastructure devices.

\- Online and offline device statistics.

\- Alert and helpdesk ticket summaries.

\- Dashboard charts and recent activities.



\### 2. Device Management

\- Add, edit and delete devices.

\- View device information.

\- Search and filter devices.

\- Monitor device availability.



\### 3. Infrastructure Monitoring

\- Automatic device monitoring.

\- Manual monitoring option.

\- Device online/offline status tracking.

\- Monitoring history.



\### 4. Alert Management

\- Generate alerts for device issues.

\- View active alerts.

\- Resolve alerts.

\- Export alert records to CSV.



\### 5. Helpdesk Management

\- Create and manage support tickets.

\- Assign tickets to staff members.

\- Update ticket priority and status.

\- Search and filter tickets.

\- Track ticket resolution time.

\- Monitor staff workload and performance.

\- Export tickets to CSV.



\## Installation



\### Step 1: Clone the repository



```bash

git clone https://github.com/kishorekishore92861-lang/InfraWatch.git

cd InfraWatch

```



\### Step 2: Install dependencies



```bash

py -m pip install Flask APScheduler

```



\### Step 3: Database setup



InfraWatch uses SQLite for storing device, monitoring, alert and helpdesk information.



Initialize the database using the project's database setup process before running the application.



\*\*Note:\*\* Database files are excluded from GitHub. Do not upload personal or working database files.



\### Step 4: Run the application



```bash

py app.py

```



\### Step 5: Open in browser



```text

http://127.0.0.1:8000

```



\## Project Structure



```text

InfraWatch/

│

├── app.py

├── database\_setup.py

├── update\_db.py

├── .gitignore

├── README.md

│

├── static/

│   └── style.css

│

├── templates/

│   ├── index.html

│   ├── devices.html

│   ├── monitoring.html

│   ├── alerts.html

│   ├── helpdesk.html

│   └── other templates

│

└── supporting Python files

```



\## Data Export



The application supports CSV exports for:

\- Helpdesk tickets

\- Monitoring history

\- Alerts



\## Purpose



This project demonstrates practical skills in Python web development, database management, infrastructure monitoring, automation, and helpdesk management.



\## Author



\*\*Kishore Kumar S\*\*



\## GitHub Repository



https://github.com/kishorekishore92861-lang/InfraWatch



