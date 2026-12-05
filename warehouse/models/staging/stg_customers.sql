select
    cast(customer_id as integer) as customer_id,
    cast(segment as varchar) as segment,
    cast(region as varchar) as region,
    cast(signup_date as date) as signup_date
from {{ ref('customers') }}
