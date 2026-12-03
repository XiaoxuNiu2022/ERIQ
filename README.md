
# ERIQ

ERIQ is an automated DBMS testing tool that detects DBMS bugs by constructing <u>E</u>quivalent <u>R</u>epresentations of <u>I</u>ntermediate <u>Q</u>uery results and checking whether the corresponding SQL variants return consistent results.

# Getting Started

## Requirements:

* Python
* Docker and Docker Compose
* The DBMS that you want to test (currently support MySQL, MariaDB, Percona and OceanBase)

## Run ERIQ:
```
cd ERIQ

# Test MySQL
python3 main.py run mysql --hours 24

# Test MariaDB
python3 main.py run mariadb --hours 24

# Test Percona
python3 main.py run percona --hours 24

# Test OceanBase
python3 main.py run oceanbase --hours 24
```

# Bug List
| ID | DBMS | Version | Bug | Status | Severity |
| --- | --- | --- | --- | --- | --- |
| 1 | MySQL | 9.6.0 | [MySQL-120844](https://bugs.mysql.com/bug.php?id=120844) | Fixed | Serious |
| 2 | MySQL | 9.6.0 | [MySQL-120854](https://bugs.mysql.com/bug.php?id=120854) | Fixed | Serious |
| 3 | MySQL | 9.6.0 | [MySQL-120855](https://bugs.mysql.com/bug.php?id=120855) | Fixed | Serious |
| 4 | MySQL | 9.6.0 | [MySQL-120291](https://bugs.mysql.com/bug.php?id=120291) | Confirmed | Serious |
| 5 | MySQL | 9.6.0 | [MySQL-120292](https://bugs.mysql.com/bug.php?id=120292) | Confirmed | Serious |
| 6 | MySQL | 9.6.0 | [MySQL-120293](https://bugs.mysql.com/bug.php?id=120293) | Confirmed | Critical |
| 7 | MySQL | 9.6.0 | [MySQL-120294](https://bugs.mysql.com/bug.php?id=120294) | Confirmed | Non-critical |
| 8 | MySQL | 9.6.0 | [MySQL-120302](https://bugs.mysql.com/bug.php?id=120302) | Confirmed | Serious |
| 9 | MySQL | 9.6.0 | [MySQL-120344](https://bugs.mysql.com/bug.php?id=120344) | Confirmed | Serious |
| 10 | MySQL | 9.6.0 | [MySQL-120555](https://bugs.mysql.com/bug.php?id=120555) | Confirmed | Serious |
| 11 | MySQL | 9.6.0 | [MySQL-120836](https://bugs.mysql.com/bug.php?id=120836) | Confirmed | Serious |
| 12 | MySQL | 9.6.0 | [MySQL-120837](https://bugs.mysql.com/bug.php?id=120837) | Confirmed | Serious |
| 13 | MySQL | 9.6.0 | [MySQL-120838](https://bugs.mysql.com/bug.php?id=120838) | Confirmed | Serious |
| 14 | MySQL | 9.6.0 | [MySQL-120839](https://bugs.mysql.com/bug.php?id=120839) | Confirmed | Serious |
| 15 | MySQL | 9.6.0 | [MySQL-120840](https://bugs.mysql.com/bug.php?id=120840) | Confirmed | Serious |
| 16 | MySQL | 9.6.0 | [MySQL-120841](https://bugs.mysql.com/bug.php?id=120841) | Confirmed | Serious |
| 17 | MySQL | 9.6.0 | [MySQL-120842](https://bugs.mysql.com/bug.php?id=120842) | Confirmed | Serious |
| 18 | MySQL | 9.6.0 | [MySQL-120843](https://bugs.mysql.com/bug.php?id=120843) | Confirmed | Serious |
| 19 | MySQL | 9.6.0 | [MySQL-120845](https://bugs.mysql.com/bug.php?id=120845) | Confirmed | Serious |
| 20 | MySQL | 9.6.0 | [MySQL-120846](https://bugs.mysql.com/bug.php?id=120846) | Confirmed | Serious |
| 21 | MySQL | 9.6.0 | [MySQL-120847](https://bugs.mysql.com/bug.php?id=120847) | Confirmed | Serious |
| 22 | MySQL | 9.6.0 | [MySQL-120848](https://bugs.mysql.com/bug.php?id=120848) | Confirmed | Serious |
| 23 | MySQL | 9.6.0 | [MySQL-120852](https://bugs.mysql.com/bug.php?id=120852) | Confirmed | Serious |
| 24 | MySQL | 9.6.0 | [MySQL-120853](https://bugs.mysql.com/bug.php?id=120853) | Confirmed | Serious |
| 25 | MySQL | 9.6.0 | [MySQL-120857](https://bugs.mysql.com/bug.php?id=120857) | Confirmed | Serious |
| 26 | MySQL | 9.6.0 | [MySQL-120911](https://bugs.mysql.com/bug.php?id=120911) | Confirmed | Serious |
| 27 | MariaDB | 12.2.2 | [MDEV-40143](https://jira.mariadb.org/browse/MDEV-40143) | Fixed | Major |
| 28 | MariaDB | 12.2.2 | [MDEV-40245](https://jira.mariadb.org/browse/MDEV-40245) | Confirmed | Critical |
| 29 | MariaDB | 12.2.2 | [MDEV-40248](https://jira.mariadb.org/browse/MDEV-40248) | Confirmed | Major |
| 30 | MariaDB | 12.2.2 | [MDEV-40251](https://jira.mariadb.org/browse/MDEV-40251) | Confirmed | Major |
| 31 | MariaDB | 12.2.2 | [MDEV-40252](https://jira.mariadb.org/browse/MDEV-40252) | Confirmed | Major |
| 32 | MariaDB | 12.2.2 | [MDEV-40254](https://jira.mariadb.org/browse/MDEV-40254) | Confirmed | Major |
| 33 | MariaDB | 12.2.2 | [MDEV-40255](https://jira.mariadb.org/browse/MDEV-40255) | Confirmed | Major |
| 34 | MariaDB | 12.2.2 | [MDEV-40256](https://jira.mariadb.org/browse/MDEV-40256) | Confirmed | Major |
| 35 | MariaDB | 12.2.2 | [MDEV-40258](https://jira.mariadb.org/browse/MDEV-40258) | Confirmed | Critical |
| 36 | MariaDB | 12.2.2 | [MDEV-40259](https://jira.mariadb.org/browse/MDEV-40259) | Confirmed | Minor |
| 37 | MariaDB | 12.2.2 | [MDEV-40290](https://jira.mariadb.org/browse/MDEV-40290) | Confirmed | Major |
| 38 | Percona | 8.0.45-36 | [PS-11400](https://perconadev.atlassian.net/browse/PS-11400) | Confirmed | High |
| 39 | Percona | 8.0.45-36 | [PS-11401](https://perconadev.atlassian.net/browse/PS-11401) | Confirmed | High |
| 40 | Percona | 8.0.45-36 | [PS-11402](https://perconadev.atlassian.net/browse/PS-11402) | Confirmed | High |
| 41 | Percona | 8.0.45-36 | [PS-11403](https://perconadev.atlassian.net/browse/PS-11403) | Confirmed | High |
| 42 | Percona | 8.0.45-36 | [PS-11404](https://perconadev.atlassian.net/browse/PS-11404) | Confirmed | High |
| 43 | Percona | 8.0.45-36 | [PS-11405](https://perconadev.atlassian.net/browse/PS-11405) | Confirmed | High |
| 44 | Percona | 8.0.45-36 | [PS-11406](https://perconadev.atlassian.net/browse/PS-11406) | Confirmed | High |
| 45 | Percona | 8.0.45-36 | [PS-11407](https://perconadev.atlassian.net/browse/PS-11407) | Confirmed | High |
| 46 | Percona | 8.0.45-36 | [PS-11408](https://perconadev.atlassian.net/browse/PS-11408) | Confirmed | High |
| 47 | Percona | 8.0.45-36 | [PS-11409](https://perconadev.atlassian.net/browse/PS-11409) | Confirmed | High |
| 48 | Percona | 8.0.45-36 | [PS-11410](https://perconadev.atlassian.net/browse/PS-11410) | Confirmed | High |
| 49 | Percona | 8.0.45-36 | [PS-11411](https://perconadev.atlassian.net/browse/PS-11411) | Confirmed | High |
| 50 | Percona | 8.0.45-36 | [PS-11412](https://perconadev.atlassian.net/browse/PS-11412) | Confirmed | High |
| 51 | OceanBase | 4.4.2.0 | [OceanBase-2414](https://github.com/oceanbase/oceanbase/issues/2414) | Confirmed | — |
| 52 | OceanBase | 4.4.2.0 | [OceanBase-2415](https://github.com/oceanbase/oceanbase/issues/2415) | Confirmed | — |
| 53 | OceanBase | 4.4.2.0 | [OceanBase-2416](https://github.com/oceanbase/oceanbase/issues/2416) | Confirmed | — |
| 54 | OceanBase | 4.4.2.0 | [OceanBase-2417](https://github.com/oceanbase/oceanbase/issues/2417) | Confirmed | — |
| 55 | MySQL | 9.6.0 | [MySQL-120849](https://bugs.mysql.com/bug.php?id=120849) | Duplicate | — |
| 56 | MySQL | 9.6.0 | [MySQL-120851](https://bugs.mysql.com/bug.php?id=120851) | Duplicate | — |
| 57 | MariaDB | 12.2.2 | [MDEV-40246](https://jira.mariadb.org/browse/MDEV-40246) | Duplicate | — |
| 58 | MariaDB | 12.2.2 | [MDEV-40247](https://jira.mariadb.org/browse/MDEV-40247) | Duplicate | — |
| 59 | MariaDB | 12.2.2 | [MDEV-40249](https://jira.mariadb.org/browse/MDEV-40249) | Duplicate | — |
| 60 | MariaDB | 12.2.2 | [MDEV-40250](https://jira.mariadb.org/browse/MDEV-40250) | Duplicate | — |
| 61 | MariaDB | 12.2.2 | [MDEV-40253](https://jira.mariadb.org/browse/MDEV-40253) | Duplicate | — |
| 62 | MariaDB | 12.2.2 | [MDEV-40257](https://jira.mariadb.org/browse/MDEV-40257) | Duplicate | — |
| 63 | MySQL | 9.6.0 | [MySQL-120856](https://bugs.mysql.com/bug.php?id=120856) | Confirmed | Serious |
| 64 | MariaDB | 12.2.2 | [MDEV-40291](https://jira.mariadb.org/browse/MDEV-40291) | Open | — |

> **Note:** Among the 64 reported bugs, 54 are unique and previously unknown logic bugs, 8 are duplicates of other bugs reported by ERIQ, 1 is a confirmed documentation issue, and 1 is still under investigation. 
