select
    cast(subscription_id as integer) as subscription_id,
    cast(customer_id as integer) as customer_id,
    cast(plan as varchar) as plan,
    cast(monthly_amount as decimal(12, 2)) as monthly_amount,
    cast(status as varchar) as status,
    cast(started_on as date) as started_on,
    cast(nullif(ended_on, '') as date) as ended_on
from {{ ref('subscriptions') }}
