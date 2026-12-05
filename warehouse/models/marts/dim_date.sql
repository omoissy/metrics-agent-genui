with days as (
    select cast(unnest(
        generate_series(date '2024-01-01', date '2025-12-31', interval 1 day)
    ) as date) as date_day
)

select
    cast(strftime(date_day, '%Y%m%d') as integer) as date_key,
    date_day,
    strftime(date_day, '%Y-%m') as month_label,
    strftime(date_day, '%Y') || '-Q' || cast(quarter(date_day) as varchar) as quarter_label,
    year(date_day) as year_number
from days
