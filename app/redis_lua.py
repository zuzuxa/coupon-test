# -*- coding: utf-8 -*-
"""Redis 原子预扣脚本：GET + 判断 + DECR 三步合一，消除 check-then-act 竞态"""

RECEIVE_LUA = """
local key = KEYS[1]
local s = redis.call('GET', key)
if not s then return -1 end
if tonumber(s) <= 0 then return 0 end
redis.call('DECR', key)
return 1
"""

# 返回约定：1 = 抢到；0 = 已抢完；-1 = 库存未初始化
