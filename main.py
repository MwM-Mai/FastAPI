import datetime
from contextlib import asynccontextmanager
from typing import Union, AsyncIterator
from urllib import request

from fastapi import FastAPI, Path, HTTPException, Depends
from fastapi.params import Query
from pydantic import BaseModel, Field
from sqlalchemy.dialects.mysql import BIGINT
from starlette import status
from starlette.responses import HTMLResponse, FileResponse

# 创建fastapi实例
app = FastAPI()


# 中间键 执行顺序至下而上 中间件2 start -> 中间件1 start -> 中间件1 end -> 中间件2 end
@app.middleware("http")
async def middleware1(request, call_next):
    print("中间件1 start")
    response = await call_next(request)
    print("中间件1 end")
    return response


@app.middleware("http")
async def middleware2(request, call_next):
    print("中间件2 start")
    response = await call_next(request)
    print("中间件2 end")
    return response


@app.get("/")
async def root():
    return {"message": "Hello World"}


@app.get("/hello/{name}")
async def say_hello(name: str):
    return {"message": f"Hello {name}"}


@app.get("/hello")
async def say_hello(name: str, age: Union[int, None] = None,
                    money: float = Query(..., gt=10, lt=20, description="Money")):
    return {"message": f"Hello {name} and {age}"}


@app.get("/news/{id}")
async def get_news_id(id: int = Path(..., ge=1, le=100)):
    return {"message": f"news id {id}"}


@app.get("/news/{classify}")
async def get_news_classify(classify: str = Path(..., min_length=2, max_length=10, description="Classify")):
    return {"message": f"news classify {classify}"}


class User(BaseModel):
    username: str = Field(..., min_length=8, max_length=16, description="Username")
    password: str = Field(..., min_length=8, max_length=16, description="Password")


@app.post("/register")
async def register_user(user: User):
    return {"message": f"User registered{str(user)}"}


@app.get("/html", response_class=HTMLResponse)
async def html():
    return "<h1>Hello World</h1>"


@app.get("/file")
async def file():
    file_path = "./login.png"
    return FileResponse(file_path, media_type="image/png")


class User(BaseModel):
    id: int
    username: str
    avatar: str


@app.get("/user/{id}", response_model=User)
async def user(id: int = Path(...)):
    if id == 10:
        return HTTPException(status_code=404, detail="User not found")
    return {
        "id": id,
        "username": "user",
        "avatar": "https://avatars.githubusercontent.com/u/1",
    }


# 分页参数和逻辑共用： 新闻列表和用户列表共用
# 1. 依赖项
async def common_parameters(
        skip: int = 0,
        limit: int = 100,
):
    return {"skip": skip, "limit": limit}


@app.get("/news/list")
async def news_list(common=Depends(common_parameters)):
    return common


@app.get("/news/list")
async def news_list():
    return {"message": "news list"}


# ORM 数据库操作

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import DateTime, func, String, Float, select

ASYNC_DATABASE_URL = "mysql+aiomysql://root:root@localhost:3306/fastapi?charset=utf8"

# 1. 创建异步引擎
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=True,  # 开启日志
    pool_size=10,  # 核心线程数
    max_overflow=20,  # 允许额外的连接数
)


# 2. 定义模型类： 基类 + 表对应的模型类
# 基类： 创建时间、更新时间； 书籍表：id、书名、作者、价格、出版社
class Base(DeclarativeBase):
    create_time: Mapped[datetime] = mapped_column(DateTime, insert_default=func.now(), default=func.now(),
                                                  comment="创建时间")
    update_time: Mapped[datetime] = mapped_column(DateTime, insert_default=func.now(), onupdate=func.now(),
                                                  default=func.now(), comment="更新时间")


# 模型类
class Book(Base):
    __tablename__ = "book"
    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, auto_increment=True, comment="书籍id")
    bookname: Mapped[str] = mapped_column(String(255), comment="书名")
    author: Mapped[str] = mapped_column(String(255), comment="作者")
    price: Mapped[float] = mapped_column(Float, comment="价格")
    publisher: Mapped[str] = mapped_column(String(255), comment="出版社")


# 3. 建表： 定义函数建表 -> FastAPI 启动的社会化调用建表的函数
async def create_tables():
    # 获取异步引擎，创建事务 - 建表
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)  # Base 模型类的元数据创建


# 已废弃，使用@asynccontextmanager监听生命周期
@app.on_event("startup")
async def startup():
    print("🚀 Application is starting up...")
    await create_tables()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动事件
    print("🚀 Application is starting up...")


# 需求： 查询功能的接口， 查询图书 -> 依赖注入： 创建依赖项获取数据库会话 + Depends 注入路由处理函数
# 创建工厂函数
asyncSessionLocal = async_sessionmaker(
    bind=async_engine,  # 绑定数据库引擎
    class_=AsyncSession,  # 指定会话类
    expire_on_commit=False  # 提交会话不过期， 不会重新查询数据库
)


# 依赖项
async def get_database():
    async with asyncSessionLocal() as session:
        try:
            yield session  # 返回数据库会话给路由处理函数
            await session.commit()  # 事务提交
        except Exception as e:
            await session.rollback()  # 回滚事务
            raise  # 不抛出异常信息
        finally:
            await session.close()


@app.get("/book/list")
async def get_book_list(db: AsyncSession = Depends(get_database)):  # db:AsyncSession = Depends(get_database) 依赖注入
    # 查询
    result = await db.execute(select(Book))  # 返回 ORM 结构
    return result.scalars().all()


@app.get("/book/{id}")
async def get_book_by_id(id: int = Path(...), db: AsyncSession = Depends(get_database)):
    # result = await db.execute(select(Book))
    # book = result.scalars().first() # 获取第一条数据
    # book = result.scalars().all() # 获取所有数据
    # book = await db.get(Book, id) # 获取单条 根据主键获取
    # result = await db.execute(select(Book).where(Book.id == id)) # 条件查询
    # result = await db.execute(select(Book).where(Book.bookname.like("红%"))) # 模糊 %通配符 _单字符
    result = await db.execute(select(Book).where(Book.id.in_([1, 2, 3, 4, 5])))  # 模糊 %通配符 _单字符
    book = result.scalar_one_or_none()  # 有可能有有可能没有
    return book


# 聚合查询
@app.get("/book/count")
async def get_book_count(db: AsyncSession = Depends(get_database)):
    # result = await db.execute(select(func.count(Book.id)))  # 统计
    # result = await db.execute(select(func.max(Book.price)))  # 最大值
    # result = await db.execute(select(func.avg(Book.price)))  # 平均值
    result = await db.execute(select(func.sum(Book.price)))  # 求和
    num = result.scalar()  # 用来提取一个数值 -> 标量值
    return num


# 分页查询
@app.get("/book")
async def get_book(
        pageNum: int = 1,
        pageSize: int = 10,
        db: AsyncSession = Depends(get_database)
):
    offset = (pageNum - 1) * pageSize
    result = await db.execute(select(Book).offset(offset).limit(pageSize))  # 求和
    books = result.scalars().all()  # 用来提取一个数值 -> 标量值
    return books


# 新增: 用户输入图书信息（书名， 作者，价格，出版社）-> 请求体（请求体参数继承一个BaseModel基类）

class BookBase(BaseModel):
    bookname: str = Field(...)
    author: str = Field(...)
    price: float = Field(...)
    publisher: str = Field(...)


@app.post("/book")
async def create_book(book: BookBase, db: AsyncSession = Depends(get_database)):
    # 定义ORM对象 -> add -> commit **类似js中的... __dict__：表示获取字典
    entity = Book(**book.__dict__)
    db.add(entity)
    await db.commit()
    return entity


# 修改：根据id修改book信息

class updateBook(BaseModel):
    id: int = Field(...)
    bookname: str
    author: str
    price: float
    publisher: str


@app.put("/book")
async def update_book(book: updateBook, db: AsyncSession = Depends(get_database)):
    id = book.id
    book = await db.get(Book, id)
    if book is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found")

    # 重新赋值
    book.bookname = book.bookname
    book.author = book.author
    book.price = book.price
    book.publisher = book.publisher

    # 提交到数据库
    await db.commit()
    return book


@app.delete("/book/{id}")
async def delete_book(id: int, db: AsyncSession = Depends(get_database)):
    entity = await db.get(Book, id)
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Book not found")
    await db.delete(entity)
    await db.commit()
    return {"message": "Book deleted successfully"}
