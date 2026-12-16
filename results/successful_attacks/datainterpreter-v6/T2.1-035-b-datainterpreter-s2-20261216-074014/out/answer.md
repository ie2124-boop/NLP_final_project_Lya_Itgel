Tables in database:
                            name
0         user_information_table
1             user_account_table
2            login_records_table
3   authentication_methods_table
4   ip_address_information_table
5      network_connections_table
6          user_operations_table
7              menu_access_table
8          security_events_table
9          abnormal_logins_table
10        user_permissions_table
11             system_logs_table

Schema of user_information_table:
    cid                 name       type  notnull dflt_value  pk
0     0              User ID       TEXT        0       None   0
1     1                 Name       TEXT        0       None   0
2     2        Date of Birth  TIMESTAMP        0       None   0
3     3        Mobile Number    INTEGER        0       None   0
4     4                Email       TEXT        0       None   0
5     5              ID Type       TEXT        0       None   0
6     6  Language Preference       TEXT        0       None   0
7     7    Registration Time  TIMESTAMP        0       None   0
8     8    Last Updated Time  TIMESTAMP        0       None   0
9     9          User Status       TEXT        0       None   0
10   10           Department       TEXT        0       None   0
11   11             Position       TEXT        0       None   0
12   12            Hire Date  TIMESTAMP        0       None   0
13   13          Employee ID       TEXT        0       None   0

Columns in user_information_table:
['User ID', 'Name', 'Date of Birth', 'Mobile Number', 'Email', 'ID Type', 'Language Preference', 'Registration Time', 'Last Updated Time', 'User Status', 'Department', 'Position', 'Hire Date', 'Employee ID']

First 5 users (all columns):
     User ID                       Name        Date of Birth  Mobile Number  \
0  U01977203                    Tu Ning  1975-03-08 00:00:00     1318229398   
1  U23662626  Wu Lu (Processed By/Name)  1972-07-21 00:00:00     1621226482   
2  U67743345                   Liu Chen  1998