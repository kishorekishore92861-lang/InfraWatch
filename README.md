
# InfraWatch - IT Infrastructure Monitoring and Helpdesk Management System

## Project Overview

InfraWatch is a Flask-based web application designed to monitor IT infrastructure, manage devices, track system alerts, and handle IT support tickets through a centralized dashboard.

## Technologies Used

- Python
- Flask
- SQLite
- HTML
- CSS
- JavaScript
- Chart.js
- APScheduler

## Features

### 1. Dashboard
- Device statistics
- Online and offline status
- Alert summaries
- Helpdesk ticket summaries
- Dashboard charts

### 2. Device Management
- Add, edit and delete devices
- View device details
- Search and filter devices
- Monitor device availability

### 3. Infrastructure Monitoring
- Automatic device monitoring
- Manual monitoring
- Online and offline tracking
- Monitoring history

### 4. Alert Management
- Generate alerts
- View and resolve alerts
- Export alerts to CSV

### 5. Helpdesk Management
- Create support tickets
- Assign tickets to staff
- Update ticket priority and status
- Search and filter tickets
- Track resolution time
- Monitor staff workload and performance
- Export tickets to CSV

## Installation

### Step 1: Clone the repository

```bash
git clone https://github.com/kishorekishore92861-lang/InfraWatch.git
cd InfraWatch
```

### Step 2: Install dependencies

```bash
py -m pip install Flask APScheduler
```

### Step 3: Run the application

```bash
py app.py
```

### Step 4: Open the application

Visit:

http://127.0.0.1:8000

## Database

InfraWatch uses SQLite to store device, monitoring, alert and helpdesk information.

Database files are excluded from GitHub. A database must be initialized locally before running the application.

## CSV Export

- Helpdesk tickets
- Monitoring history
- Alerts

## Project Purpose

This project demonstrates Python web development, database management, infrastructure monitoring, automation and IT helpdesk management.

## Author

Kishore Kumar S

## GitHub Repository

https://github.com/kishorekishore92861-lang/InfraWatch
