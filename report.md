# Data Orbit - AWS usage insights

- **Total spend:** $4,317,761 across 150 active customers and 6 services.
- **Trend:** monthly cost moved from $28,603 to $316,458 (+1006%), averaging +11.9% month over month.
- **Biggest service:** EC2 at 32.0% of spend; smallest is Lambda at 7.2%.
- **Best industry by cost per customer:** Media ($40,248 each).
- **Concentration:** the top 3 customers account for 24.7% of spend.
- **Growing accounts:** 81 customers grew more than 15% over the last quarter.
- **Churn risk:** 6 customers cut spend by more than 30%, $5,846 lost per quarter.
- **Cross-sell:** 57 growing customers use 2 or fewer services. Least adopted service overall: EC2.

## Top 10 customers

    company industry       tier  total_cost  services_used
Company_023    Media Enterprise   425749.92              6
Company_143  Fintech Enterprise   340040.23              5
Company_100   Retail Enterprise   302515.69              5
Company_003  Fintech Enterprise   225752.34              6
Company_116     SaaS Enterprise   210524.59              6
Company_110  Fintech Enterprise   190143.31              6
Company_012     SaaS Enterprise   171535.69              3
Company_137    Media Enterprise   162154.48              3
Company_104   Gaming Enterprise   121433.78              3
Company_101   Gaming Enterprise   112810.21              5

## Churn-risk customers (top 10)

    company    tier  prev_cost  recent_cost  change_pct
Company_017  Growth     4061.5       1485.0       -63.4
Company_081  Growth     2448.5        638.1       -73.9
Company_148  Growth      991.3        203.1       -79.5
Company_057 Startup      726.3        202.5       -72.1
Company_052 Startup      113.5         33.6       -70.4
Company_069 Startup       96.8         29.7       -69.3

## Cross-sell targets (top 10)

    company   industry       tier  recent_cost  change_pct  services_used suggested_service
Company_006    Fintech Enterprise      19379.6         5.6              1               RDS
Company_132       SaaS Enterprise      19039.4        40.2              2               RDS
Company_073 Healthcare Enterprise      17298.2        22.2              1               RDS
Company_024     Gaming Enterprise       7211.1        17.0              1               RDS
Company_066      Media     Growth       6724.4        20.9              2          DynamoDB
Company_121     Gaming     Growth       5430.4        32.5              1          DynamoDB
Company_063     Retail     Growth       4097.0        13.2              2          DynamoDB
Company_090    Fintech     Growth       3871.7        12.8              2               RDS
Company_079 Healthcare     Growth       3723.4         8.8              2               RDS
Company_007     Retail     Growth       3595.9        15.1              2          DynamoDB