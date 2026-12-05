select
    customer_id,
    segment,
    region,
    signup_date
from {{ ref('stg_customers') }}
