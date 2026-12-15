# -*- coding: utf-8 -*-
"""HTTP 路由层：每个模块一个 APIRouter，统一挂 /api 前缀。

约定：状态一律从 request.app.state.ztp（AppState）取，不在路由里保存全局变量。
"""
