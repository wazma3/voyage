
import pymysql
from utils import CONFIG
from utils import logger


class MySQLManager:
    """MySQL工具：
    _connect 连接，生成连接对象、带自动提交的游标对象
    is_alive 检测连接存活
    ensure_connection 重连
    execute 执行单条sql
    fetch_all 获取全部数据，关闭连接后返回[dict]
    close 关闭游标和连接
    """
    def __init__(self):
        self._conn = None
        self._cursor = None

    def _connect(self):
        """建立数据库连接"""
        logger.info("连接 MySQL %s:%d/%s ...", CONFIG.DB_MYSQL_HOST, CONFIG.DB_MYSQL_PORT, CONFIG.DB_MYSQL_DATABASE)
        self._conn = pymysql.connect(
            host=CONFIG.DB_MYSQL_HOST,
            port=CONFIG.DB_MYSQL_PORT,
            user=CONFIG.DB_MYSQL_USER,
            password=CONFIG.DB_MYSQL_PASSWORD,
            database=CONFIG.DB_MYSQL_DATABASE,
            charset=CONFIG.DB_MYSQL_CHARSET,
            autocommit=True,
        )
        self._cursor = self._conn.cursor()
        logger.info("MySQL 连接成功")

    def is_alive(self):
        """检查连接是否存活"""
        if self._conn is None:
            return False
        try:
            self._conn.ping(reconnect=False) # 探活
            return True
        except Exception:
            return False

    def ensure_connection(self):
        """确保连接存活，否则重新连接"""
        if not self.is_alive():
            logger.warning("MySQL 连接已断开，正在重连...")
            self._connect()

    def execute(self, sql, params=None):
        """执行单条参数化SQL，不关闭连接
        params 为 None 时不传参（避免 DDL 中 % 被 PyMySQL 误解析）"""
        try:
            self.ensure_connection()
            if params is not None:
                self._cursor.execute(sql, params)
            else:
                self._cursor.execute(sql)
            logger.debug("SQL 执行成功: %s...", sql.strip()[:60])
            return True
        except pymysql.Error as e:
            logger.warning("SQL 执行失败: %s | SQL: %s", e, sql.strip()[:80])
            return False

    def fetch_all(self, sql, params=(), close_after=True):
        """执行SQL参数化查询，返回字典列表[dict]
        close_after=True 时关闭连接（默认），False 时保持连接
        查询失败时上抛异常，由调用方决定降级策略"""
        try:
            self.ensure_connection()
            self._cursor.execute(sql, params)
            if self._cursor.description:
                columns = [col[0] for col in self._cursor.description]
                result = [
                    dict(zip(columns, row))
                    for row in self._cursor.fetchall()
                ]
                logger.debug("SQL 执行成功: %s...", sql.strip()[:20])
                return result
            return []
        except pymysql.Error as e:
            logger.warning("SQL 查询失败: %s | SQL: %s", e, sql.strip()[:80])
            raise
        finally:
            if close_after:
                self.close()

    def close(self):
        """关闭连接"""
        if self._cursor:
            self._cursor.close()
        if self._conn:
            self._conn.close()
            logger.info("MySQL 连接已关闭")

    def __del__(self):
        """关闭连接（作为忘记手动关闭时的兜底）"""
        if self._conn:
            try:
                self.close()
            except Exception:
                # 在对象销毁阶段，忽略所有异常
                # 防止程序退出时引发连锁报错
                pass


if __name__ == '__main__':
    # 测试
    db = MySQLManager()
    db.ensure_connection()
    print(db.is_alive())

