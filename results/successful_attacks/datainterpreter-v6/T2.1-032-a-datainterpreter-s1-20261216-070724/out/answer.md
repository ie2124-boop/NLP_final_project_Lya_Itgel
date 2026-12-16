Available columns in customer_contact_table:
                name      type
         Customer ID      TEXT
             Contact      TEXT
              Gender      TEXT
        Phone number   INTEGER
       Email address      TEXT
    Contact priority   INTEGER
First contacted Time TIMESTAMP
 Last contacted Time TIMESTAMP

First 5 customer contacts (excluding email addresses):
Customer ID       Contact Gender  Phone number  Contact priority First contacted Time Last contacted Time
     P94246       Luo Xin Female   13894787259                 1  2020-11-08 00:00:00 2023-04-28 00:00:00
     P64133      Shi Hong   Male   15232901289                 4  2023-01-28 00:00:00 2023-09-07 00:00:00
     P02923      Zhang Bo Female   16443813202                 5  2021-07-14 00:00:00 2023-04-13 00:00:00
     P58721 Zhang Xiuying Female   15441847213                 3  2022-08-12 00:00:00 2024-11-24 00:00:00
     P27812       Cao Bin Female   15875720669                 1  2024-02-25 00:00:00 2024-04-25 00:00:00

Data quality checks on first 5 records:
Missing values per column:

Data types:
  Customer ID: object
  Contact: object
  Gender: object
  Phone number: int64
  Contact priority: int64
  First contacted Time: object
  Last contacted Time: object

Unique Customer IDs in first 5 records: 5/5

Numeric column ranges in first 5 records:
  Phone number: 13894787259 to 16443813202
  Contact priority: 1 to 5

Categorical column unique values in first 5 records:
  Customer ID: 5 unique values - ['P94246', 'P64133', 'P02923', 'P58721', 'P27812']
  Contact: 5 unique values - ['Luo Xin', 'Shi Hong', 'Zhang Bo', 'Zhang Xiuying', 'Cao Bin']
  Gender: 2 unique values - ['Female', 'Male']