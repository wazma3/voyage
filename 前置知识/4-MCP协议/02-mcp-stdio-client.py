import asyncio, os, sys
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

# 配置mcp服务器脚本路径
server_script = r"./01-mcp-stdio-server.py"

# 中文乱码开关
fix_server_encoding = True

if fix_server_encoding:
    env = os.environ.copy() # 复制一套环境变量
    env["PYTHONUTF8"] = '1' # 设置为utf8编码
    ''' 关于mcpserver作为子进程输出中文乱码：
    1. py解释器没有精确识别win系统的具体版本的功能
        只能武断的认为win系统就是gbk编码方式
    2. mcp stdio模式下 mcpserver通过mcpclient的子进程执行
        mcpserver的一切输出都会按照gbk的方式进行解码
    3. 当win系统本身默认支持utf8的时候，子进程输出就是utf8编码
        utf8编码的字符串按gbk的方式解码，于是乱码  
    4. env["PYTHONUTF8"] = '1' 
        让python在代码进程层面、临时、强制按utf8进行编解码
    '''
    # 创建Stdio传输层对象（或者叫参数对象）
    transport = StdioTransport(
        command=sys.executable, # mcp server的py解释器路径
        args=[server_script], # mcp server脚本的路径
        env=env # 传入环境变量，设置utf8编码
    )
    ''' 关于 Stdio传输层参数对象 StdioTransport：
    1. 因为要解决mcpserver子进程输出的中文乱码问题
        所以必须使用 StdioTransport 传输层参数对象
        传入临时的当前系统的环境变量（设置使用utf8）   
    2. 本来会默认使用当前py解释器
        一旦使用StdioTransport，就必须指定mcpserver的启动命令和参数
        command=sys.executable 就是当前环境下py解释器的绝对路径
        args=[server_script] 就是mcpserver脚本文件的路径
        command+args➡️ 
            ..../python.exe ./01-mcp-stdio-server.py
    '''

    # 实例化mcp客户端
    mcp_client = Client(
        transport, # 传入Stdio传输层参数对象
        auto_initialize=False # 默认为True，False则不初始化
    )
else:
    # 实例化mcp客户端
    mcp_client = Client(
        server_script, # 直接传入mcp server脚本的路径
        auto_initialize=False # 默认为True，False则不初始化
    )

# TODO 异步执行
async def run_client():
    async with mcp_client:
        # 手动初始化会话：告诉服务端 “我客户端连上了”
        # async with Client(...): 这样用就不用手动初始化了
        response = await mcp_client.initialize()
        print('session response ➡️ ：', response)

        # 列出服务端提供的工具列表
        tools = await mcp_client.list_tools()
        print('MCP stdio tools➡️ ：', tools)

        # 调用服务端工具：获取天气
        result = await mcp_client.call_tool(
            name="get_weather",
            arguments={}
        )
        print('MCP stdio function call get_weather➡️ ：', result)

        # 终止子进程，避免退出时的资源清理警告
        await mcp_client.transport.close()

    return


if __name__ == "__main__":
    # 异步执行函数
    asyncio.run(run_client())

    ''' 
    一、关于异步函数
    1. async def ... 
        这是个异步函数，里边可以写 await
    2. async with ...
        异步的网络资源上下文管理器
        保持连接的会话对象、MCP读写通道都属于网络资源
    3. await ...
        等异步任务做完，声明不占用CPU，等拿到结果再往下执行
    4. asyncio.run(异步函数())
        启动整个异步流程

    二、举例：
    1. async def 烧水()
        说明烧水是可以一边干别的、一边等的异步任务
    2. await 烧水()
        停下来等着水烧开，烧水期间CPU可以去干别的活，水开了再继续下一步
    3. async with 热水壶() as 壶
        自动异步申请水壶资源，结束后自动异步归还；
        申请、归还水壶的等待阶段，CPU可以去执行其他异步任务

    三、同步、异步
    1. 同步
        一件事做完，才能做下一件；卡在哪就原地死等，CPU闲着。
        例：盯着水壶等水开，啥也不干。
    2. 异步
        等着耗时操作的时候，CPU先去干别的；等操作完成再回来收尾。
        耗时操作都是IO操作：网络IO（等网络响应）、文件IO（等磁盘读写）
        例：烧水时去洗菜，水响了再回来。
    '''
