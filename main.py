from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, Column, Integer, String, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.exceptions import RequestValidationError

from pydantic import BaseModel, Field, field_validator
from datetime import date
from fuzzywuzzy import fuzz  # type: ignore

app = FastAPI()


# Sqlalchemy setup
SQLALCHEMY_DATABASE_URL = "sqlite:///./animals.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, 
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# DB Model
class Animal(Base):
    __tablename__ = "animals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    created_at = Column(String, index=True)

Base.metadata.create_all(bind=engine)


# FastAPI Exception Handler
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    
    for error in exc.errors():
        if error['loc'] == ('name',):
            return JSONResponse(
                status_code=400,
                content={
                    "error": "InvalidNameFormat",
                    "message": error['msg']
                }
            )


# Validators
def do_animal_exist(animal_id: int, db: Session) -> Animal:
    db_animal = db.query(Animal).filter(Animal.id == animal_id).first()
    if db_animal is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "AnimalNotFound", 
                "message": f"Animal with id '{animal_id}' not found"
            }
        )
    return db_animal


def is_name_duplicate(name: str, db: Session) -> bool:
    existing_animal = db.query(Animal).filter(
        func.lower(Animal.name) == func.lower(name)
    ).first()
    
    if existing_animal:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "DuplicateName",
                "message": f"Animal with name '{existing_animal.name}' already exists"
            }
        )
    
    return False


# Pydantic Schemas
class AnimalCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=30)

    @field_validator('name')
    def validate_name(cls, v):
        if v.endswith(' '):
            raise ValueError('Name must not end with a space')
        for char in v:
            if not (char.isalpha() or char == '-'):
                raise ValueError('Name must contain only alphabetic characters and hyphens')
        return v
        

class AnimalRead(BaseModel):
    id: int
    name: str
    created_at: str

    class Config:
        from_attributes = True 

class AnimalUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=30)

    @field_validator('name')
    def validate_name(cls, v):
        if v.endswith(' '):
            raise ValueError('Name must not end with a space')
        for char in v:
            if not (char.isalpha() or char == '-'):
                raise ValueError('Name must contain only alphabetic characters and hyphens')
        return v


#Endpoints

@app.get("/animals", response_model=list[AnimalRead])
def read_animals(sort: str = None, from_date: str = None, to_date: str = None, db: Session = Depends(get_db)):
    query = db.query(Animal)

    if from_date:
        query = query.filter(Animal.created_at >= from_date)
    if to_date:
        query = query.filter(Animal.created_at <= to_date)

    if sort:
        if sort == "name":
            query = query.order_by(Animal.name.asc())
        elif sort == "-name":
            query = query.order_by(Animal.name.desc())
        elif sort == "created_at":
            query = query.order_by(Animal.created_at.asc())
        elif sort == "-created_at":
            query = query.order_by(Animal.created_at.desc())
        else:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "InvalidSortParameter",
                    "message": "Invalid sort parameter. Allowed: name, -name, created_at, -created_at"
                }
            )

    animals = query.all()
    return animals


@app.get("/animals/search", response_model=list[AnimalRead])
def search_animals(name: str, from_date: str = None, to_date: str = None, sort: str = None, db: Session = Depends(get_db)):
    all_animals = read_animals(sort=sort, from_date=from_date, to_date=to_date, db=db)

    # Fuzzy search
    matching_animals = []
    for animal in all_animals:
        similarity = fuzz.partial_ratio(name.lower(), animal.name.lower())
        if similarity > 70:
            matching_animals.append(animal)
    
    if not matching_animals:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "SearchNotFound",
                "message": f"No animals found matching '{name}'"
            }
        )
    
    animals = matching_animals
    
    return animals


@app.get("/animal/{animal_id}", response_model=AnimalRead)
def read_animal(animal_id: int, db: Session = Depends(get_db)):
    animal = do_animal_exist(animal_id, db)
    
    return animal


@app.post("/animal", response_model=AnimalRead)
def create_animal(animal: AnimalCreate, db: Session = Depends(get_db)):

    is_name_duplicate(animal.name, db)

    db_animal = Animal(name=animal.name, created_at=date.today().isoformat())
    db.add(db_animal)
    db.commit()
    db.refresh(db_animal)
    return db_animal


@app.put("/animal/{animal_id}", response_model=AnimalRead)
def update_animal(animal_id: int, animal: AnimalUpdate, db: Session = Depends(get_db)):
    db_animal = do_animal_exist(animal_id, db)
    
    is_name_duplicate(animal.name, db)
    
    db_animal.name = animal.name
    db.commit()
    db.refresh(db_animal)       
    return db_animal


@app.delete("/animal/{animal_id}")
def delete_animal(animal_id: int, db: Session = Depends(get_db)):
    db_animal = do_animal_exist(animal_id, db)
    db.delete(db_animal)
    db.commit()
    return {"message": f"Animal with id '{animal_id}' deleted successfully"}