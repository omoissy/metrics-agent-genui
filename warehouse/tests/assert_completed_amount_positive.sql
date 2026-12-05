select order_id
from {{ ref('fct_orders') }}
where status = 'completed'
  and (amount is null or amount <= 0)
