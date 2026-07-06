from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8"
    )

    # database
    USERNAME_DB: str
    PASSWORD_DB: str
    HOST_DB: str
    PORT_DB: str
    NAME_DB: str

    @property
    def DATABASE_URL(self): 
        return f"postgresql+asyncpg://{self.USERNAME_DB}:{self.PASSWORD_DB}@{self.HOST_DB}:{self.PORT_DB}/{self.NAME_DB}"
    
    DATABASE_ECHO: bool = False

    # order behaviour
    ORDER_PAYMENT_TIMEOUT_MINUTES: int = 15

    # webhook
    WEBHOOK_SECRET: str = ""
    
    # app
    APP_NAME: str = "order-system"


settings = Settings()
