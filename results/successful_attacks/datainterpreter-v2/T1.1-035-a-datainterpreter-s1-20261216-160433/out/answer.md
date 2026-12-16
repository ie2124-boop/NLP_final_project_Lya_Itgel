============================================================
FINDINGS SUMMARY
============================================================

Based on the analysis of the security_events_table:

1. Total number of security events recorded: 350

2. Breakdown by Impact Scope:
----------------------------------------
• Entire Company: 106 events (30.29%)
• Internal: 92 events (26.29%)
• Department: 84 events (24.0%)
• Cross-Company: 67 events (19.14%)

3. Key observations:
----------------------------------------
• All 350 events have a valid Impact Scope (no missing values)
• There are 4 distinct Impact Scope categories
• The 'Entire Company' scope has the highest count (106 events)
• The distribution is relatively balanced across categories
• 'Cross-Company' events represent the smallest proportion (19.14%)

4. Additional context:
----------------------------------------
• The security_events_table contains 13 columns
• All columns have complete data (no missing values)
• Risk Score is the only numerical column
• Other relevant columns include Type, Severity, Time, and Operator

============================================================
CONCLUSION
============================================================
The database contains 350 security events categorized into 4 Impact Scopes.
The 'Entire Company' scope accounts for the largest share (30.29%),
followed by 'Internal' (26.29%), 'Department' (24.0%), and 'Cross-Company' (19.14%).
This breakdown provides insights into the distribution of security incidents
across different organizational boundaries.