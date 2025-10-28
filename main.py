from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
from dotenv import load_dotenv
import httpx
import random
import os
from PIL import Image, ImageDraw, ImageFont

# Load environment variables
load_dotenv()

# Database setup
DATABASE_URL = os.getenv("DATABASE_URL", "mysql+pymysql://user:password@localhost:3306/countries_db")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Database Model
class Country(Base):
    __tablename__ = "countries"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), unique=True, nullable=False, index=True)
    capital = Column(String(255), nullable=True)
    region = Column(String(100), nullable=True)
    population = Column(Integer, nullable=False)
    currency_code = Column(String(10), nullable=True)
    exchange_rate = Column(Float, nullable=True)
    estimated_gdp = Column(Float, nullable=True)
    flag_url = Column(String(500), nullable=True)
    last_refreshed_at = Column(DateTime, default=datetime.utcnow)

# Create tables
Base.metadata.create_all(bind=engine)

# Create cache directory
os.makedirs("cache", exist_ok=True)

# FastAPI app
app = FastAPI(title="Country Currency & Exchange API", version="1.0.0")

# Global variable for last refresh time
last_refresh_time = None

# Dependency to get database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Helper function to generate summary image
def generate_summary_image(db: Session):
    """Generate a summary image with top 5 countries by GDP"""
    try:
        # Get top 5 countries by GDP
        top_countries = db.query(Country).filter(
            Country.estimated_gdp.isnot(None)
        ).order_by(Country.estimated_gdp.desc()).limit(5).all()
        
        total = db.query(Country).count()
        
        # Create image
        img = Image.new('RGB', (800, 600), color='#f0f0f0')
        draw = ImageDraw.Draw(img)
        
        # Try to use a font, fallback to default
        try:
            font_large = ImageFont.truetype("arial.ttf", 32)
            font_medium = ImageFont.truetype("arial.ttf", 24)
            font_small = ImageFont.truetype("arial.ttf", 18)
        except:
            font_large = ImageFont.load_default()
            font_medium = ImageFont.load_default()
            font_small = ImageFont.load_default()
        
        # Draw header background
        draw.rectangle([(0, 0), (800, 150)], fill='#2c3e50')
        
        # Draw title
        draw.text((50, 30), "Country Summary Report", fill='white', font=font_large)
        draw.text((50, 80), f"Total Countries: {total}", fill='white', font=font_medium)
        
        timestamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')
        draw.text((50, 115), f"Last Updated: {timestamp}", fill='white', font=font_small)
        
        # Draw top 5 section
        draw.text((50, 180), "Top 5 Countries by Estimated GDP:", fill='#2c3e50', font=font_medium)
        
        y_pos = 230
        for i, country in enumerate(top_countries, 1):
            # Country rank and name
            country_text = f"{i}. {country.name}"
            draw.text((70, y_pos), country_text, fill='#34495e', font=font_small)
            
            # GDP value
            if country.estimated_gdp:
                gdp_text = f"GDP: ${country.estimated_gdp:,.2f}"
                draw.text((90, y_pos + 25), gdp_text, fill='#27ae60', font=font_small)
            
            # Currency
            if country.currency_code:
                currency_text = f"Currency: {country.currency_code}"
                draw.text((90, y_pos + 45), currency_text, fill='#7f8c8d', font=font_small)
            
            y_pos += 85
        
        # Save image
        img.save("cache/summary.png")
        return True
    except Exception as e:
        print(f"Error generating image: {e}")
        return False

# Helper function to serialize country
def serialize_country(country: Country):
    """Convert Country model to dictionary"""
    return {
        "id": country.id,
        "name": country.name,
        "capital": country.capital,
        "region": country.region,
        "population": country.population,
        "currency_code": country.currency_code,
        "exchange_rate": country.exchange_rate,
        "estimated_gdp": country.estimated_gdp,
        "flag_url": country.flag_url,
        "last_refreshed_at": country.last_refreshed_at.isoformat() + "Z" if country.last_refreshed_at else None
    }

# ==================== ENDPOINTS ====================

@app.get("/")
def read_root():
    """Root endpoint with API information"""
    return {
        "message": "Country Currency & Exchange API",
        "version": "1.0.0",
        "endpoints": {
            "refresh": "POST /countries/refresh",
            "get_all": "GET /countries",
            "image": "GET /countries/image",
            "get_one": "GET /countries/{name}",
            "delete": "DELETE /countries/{name}",
            "status": "GET /status"
        }
    }

@app.post("/countries/refresh")
async def refresh_countries(db: Session = Depends(get_db)):
    """
    Fetch country data from external APIs and store in database.
    This endpoint:
    1. Fetches country data from restcountries.com
    2. Fetches exchange rates from open.er-api.com
    3. Calculates estimated GDP for each country
    4. Updates or inserts country records
    5. Generates a summary image
    """
    global last_refresh_time
    
    try:
        # Fetch data from external APIs
        async with httpx.AsyncClient(timeout=30.0) as client:
            # Fetch countries
            countries_response = await client.get(
                "https://restcountries.com/v2/all?fields=name,capital,region,population,flag,currencies"
            )
            
            if countries_response.status_code != 200:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "error": "External data source unavailable",
                        "details": "Could not fetch data from restcountries.com"
                    }
                )
            
            countries_data = countries_response.json()
            
            # Fetch exchange rates
            rates_response = await client.get("https://open.er-api.com/v6/latest/USD")
            
            if rates_response.status_code != 200:
                raise HTTPException(
                    status_code=503,
                    detail={
                        "error": "External data source unavailable",
                        "details": "Could not fetch data from open.er-api.com"
                    }
                )
            
            rates_data = rates_response.json()
            exchange_rates = rates_data.get("rates", {})
        
        # Process each country
        countries_processed = 0
        for country_data in countries_data:
            try:
                # Extract currency code (first currency only)
                currencies = country_data.get("currencies", [])
                currency_code = None
                if currencies and len(currencies) > 0:
                    currency_code = currencies[0].get("code")
                
                # Get exchange rate for this currency
                exchange_rate = None
                if currency_code:
                    exchange_rate = exchange_rates.get(currency_code)
                
                # Calculate estimated GDP
                population = country_data.get("population", 0)
                estimated_gdp = None
                
                if currency_code and exchange_rate and population:
                    # Generate random multiplier between 1000 and 2000
                    random_multiplier = random.uniform(1000, 2000)
                    estimated_gdp = (population * random_multiplier) / exchange_rate
                elif not currency_code:
                    # No currency, set GDP to 0
                    estimated_gdp = 0
                # If currency exists but no exchange rate, leave estimated_gdp as None
                
                # Check if country already exists (case-insensitive)
                existing_country = db.query(Country).filter(
                    Country.name.ilike(country_data["name"])
                ).first()
                
                current_time = datetime.utcnow()
                
                if existing_country:
                    # Update existing country
                    existing_country.capital = country_data.get("capital")
                    existing_country.region = country_data.get("region")
                    existing_country.population = population
                    existing_country.currency_code = currency_code
                    existing_country.exchange_rate = exchange_rate
                    existing_country.estimated_gdp = estimated_gdp
                    existing_country.flag_url = country_data.get("flag")
                    existing_country.last_refreshed_at = current_time
                else:
                    # Insert new country
                    new_country = Country(
                        name=country_data["name"],
                        capital=country_data.get("capital"),
                        region=country_data.get("region"),
                        population=population,
                        currency_code=currency_code,
                        exchange_rate=exchange_rate,
                        estimated_gdp=estimated_gdp,
                        flag_url=country_data.get("flag"),
                        last_refreshed_at=current_time
                    )
                    db.add(new_country)
                
                countries_processed += 1
                
            except Exception as e:
                print(f"Error processing country {country_data.get('name', 'Unknown')}: {e}")
                continue
        
        # Commit all changes
        db.commit()
        
        # Update global refresh timestamp
        last_refresh_time = datetime.utcnow()
        
        # Generate summary image
        generate_summary_image(db)
        
        return {
            "message": "Countries refreshed successfully",
            "countries_processed": countries_processed,
            "timestamp": last_refresh_time.isoformat() + "Z"
        }
        
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "External data source unavailable",
                "details": "Request timeout while fetching external data"
            }
        )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "External data source unavailable",
                "details": f"Network error: {str(e)}"
            }
        )
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Internal server error",
                "details": str(e)
            }
        )


@app.get("/countries/image")
def get_summary_image():
    """
    Serve the generated summary image showing top countries by GDP.
    """
    image_path = "cache/summary.png"
    
    if not os.path.exists(image_path):
        raise HTTPException(
            status_code=404,
            detail={"error": "Summary image not found"}
        )
    
    return FileResponse(image_path, media_type="image/png", filename="country_summary.png")


@app.get("/countries")
def get_countries(
    region: str = None,
    currency: str = None,
    sort: str = None,
    db: Session = Depends(get_db)
):
    """
    Get all countries from database with optional filters and sorting.
    
    Query parameters:
    - region: Filter by region (e.g., ?region=Africa)
    - currency: Filter by currency code (e.g., ?currency=NGN)
    - sort: Sort results (gdp_desc or gdp_asc)
    """
    try:
        query = db.query(Country)
        
        # Apply filters
        if region:
            query = query.filter(Country.region.ilike(f"%{region}%"))
        
        if currency:
            query = query.filter(Country.currency_code == currency.upper())
        
        # Apply sorting
        if sort == "gdp_desc":
            query = query.order_by(Country.estimated_gdp.desc())
        elif sort == "gdp_asc":
            query = query.order_by(Country.estimated_gdp.asc())
        
        countries = query.all()
        
        return [serialize_country(country) for country in countries]
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"error": "Internal server error"}
        )

@app.get("/countries/{name}")
def get_country(name: str, db: Session = Depends(get_db)):
    """
    Get a single country by name (case-insensitive).
    """
    try:
        country = db.query(Country).filter(Country.name.ilike(name)).first()
        
        if not country:
            raise HTTPException(
                status_code=404,
                detail={"error": "Country not found"}
            )
        
        return serialize_country(country)
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"error": "Internal server error"}
        )


@app.delete("/countries/{name}")
def delete_country(name: str, db: Session = Depends(get_db)):
    """
    Delete a country by name (case-insensitive).
    """
    try:
        country = db.query(Country).filter(Country.name.ilike(name)).first()
        
        if not country:
            raise HTTPException(
                status_code=404,
                detail={"error": "Country not found"}
            )
        
        db.delete(country)
        db.commit()
        
        return {"message": f"Country '{country.name}' deleted successfully"}
        
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail={"error": "Internal server error"}
        )

@app.get("/status")
def get_status(db: Session = Depends(get_db)):
    """
    Get API status including total countries and last refresh timestamp.
    """
    try:
        total_countries = db.query(Country).count()
        
        return {
            "total_countries": total_countries,
            "last_refreshed_at": last_refresh_time.isoformat() + "Z" if last_refresh_time else None
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"error": "Internal server error"}
        )


# Run with: uvicorn main:app --reload