select
    subscription_id,
    customer_id,
    plan,
    monthly_amount,
    status,
    started_on,
    ended_on,
    cast(strftime(started_on, '%Y%m%d') as integer) as started_date_key
from {{ ref('stg_subscriptions') }}
