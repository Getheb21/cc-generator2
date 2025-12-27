from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import re
import sqlite3
from datetime import datetime
import os
import random
import json

app = FastAPI(
    title="Credit Card Validator & Generator API - Unlimited",
    description="Unlimited credit card validation and generation with no restrictions",
    version="7.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def init_db():
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    # Buat table tanpa constraints ketat
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS validations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            input_format TEXT,
            card_number TEXT,
            cleaned_number TEXT,
            card_type TEXT,
            is_valid BOOLEAN,
            luhn_total INTEGER,
            fraud_risk TEXT,
            expiration_month TEXT,
            expiration_year TEXT,
            cvv TEXT,
            length INTEGER,
            source TEXT DEFAULT 'validation'
        )
    ''')
    
    # Create index for faster queries
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_timestamp ON validations(timestamp)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_cleaned ON validations(cleaned_number)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_type ON validations(card_type)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_valid ON validations(is_valid)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_source ON validations(source)')
    
    conn.commit()
    conn.close()

init_db()

# ==================== MODELS ====================
class ValidationRequest(BaseModel):
    card_input: str
    check_fraud: bool = True

class ValidationResponse(BaseModel):
    original_input: str
    card_number: str
    cleaned_number: str
    card_type: str
    is_valid: bool
    luhn_total: int
    luhn_remainder: int
    fraud_risk: str
    warnings: List[str]
    suggestions: List[str]
    formatted_card: str
    expiration_month: Optional[str] = None
    expiration_year: Optional[str] = None
    cvv: Optional[str] = None
    length: int

class GenerateRequest(BaseModel):
    card_type: Optional[str] = None
    count: int = 1
    include_expiry: bool = True
    include_cvv: bool = True
    format_type: str = "pipe"  # pipe, slash, dash, plain
    validate_after_generate: bool = True

class BulkGenerateRequest(BaseModel):
    counts_by_type: Dict[str, int] = {
        "Visa": 3,
        "MasterCard": 3,
        "American Express": 2,
        "Discover": 1,
        "JCB": 1
    }
    include_expiry: bool = True
    include_cvv: bool = True
    format_type: str = "pipe"

# ==================== CC GENERATOR CLASS ====================
class CCGenerator:
    """Credit Card Generator dengan berbagai tipe kartu"""
    
    def __init__(self):
        self.card_types = {
            'Visa': {
                'prefixes': ['4'],
                'lengths': [13, 16, 19],
                'cvv_length': 3,
                'formats': ['4xxx-xxxx-xxxx-xxxx', '4xxx-xxxx-xxxx-xxxx-xxx']
            },
            'MasterCard': {
                'prefixes': ['51', '52', '53', '54', '55', '2221', '2222', '2223', '2224', '2225', 
                           '2226', '2227', '2228', '2229', '223', '224', '225', '226', '227', '228', 
                           '229', '23', '24', '25', '26', '27', '2720'],
                'lengths': [16],
                'cvv_length': 3,
                'formats': ['5xxx-xxxx-xxxx-xxxx']
            },
            'American Express': {
                'prefixes': ['34', '37'],
                'lengths': [15],
                'cvv_length': 4,
                'formats': ['3xxx-xxxxxx-xxxxx']
            },
            'Discover': {
                'prefixes': ['6011', '644', '645', '646', '647', '648', '649', '65'],
                'lengths': [16, 19],
                'cvv_length': 3,
                'formats': ['6xxx-xxxx-xxxx-xxxx']
            },
            'JCB': {
                'prefixes': ['3528', '3529', '353', '354', '355', '356', '357', '358', '359'],
                'lengths': [16, 19],
                'cvv_length': 3,
                'formats': ['35xx-xxxx-xxxx-xxxx']
            },
            'Diners Club': {
                'prefixes': ['300', '301', '302', '303', '304', '305', '36', '38'],
                'lengths': [14, 16, 19],
                'cvv_length': 3,
                'formats': ['3xxx-xxxxxx-xxxx']
            },
            'Maestro': {
                'prefixes': ['5018', '5020', '5038', '5893', '6304', '6759', '6761', '6762', '6763'],
                'lengths': [12, 13, 14, 15, 16, 17, 18, 19],
                'cvv_length': 3,
                'formats': ['5xxx-xxxx-xxxx-xxxx']
            },
            'UnionPay': {
                'prefixes': ['62'],
                'lengths': [16, 17, 18, 19],
                'cvv_length': 3,
                'formats': ['62xx-xxxx-xxxx-xxxx']
            },
            'Unknown': {
                'prefixes': [],
                'lengths': [12, 13, 14, 15, 16, 17, 18, 19],
                'cvv_length': 3,
                'formats': ['xxxx-xxxx-xxxx-xxxx']
            }
        }
        
    def luhn_checksum(self, card_number: str) -> int:
        """Calculate Luhn checksum digit"""
        def digits_of(n):
            return [int(d) for d in str(n)]
        
        digits = digits_of(card_number)
        odd_digits = digits[-1::-2]
        even_digits = digits[-2::-2]
        checksum = sum(odd_digits)
        
        for d in even_digits:
            checksum += sum(digits_of(d * 2))
        
        return (checksum * 9) % 10
    
    def generate_card_number(self, card_type: str, length: Optional[int] = None) -> str:
        """Generate valid card number dengan Luhn check"""
        if card_type not in self.card_types:
            card_type = 'Visa'  # Default
        
        prefixes = self.card_types[card_type]['prefixes']
        possible_lengths = self.card_types[card_type]['lengths']
        
        # Pilih panjang
        if length and length in possible_lengths:
            card_length = length
        else:
            card_length = random.choice(possible_lengths)
        
        # Pilih prefix
        prefix = random.choice(prefixes)
        
        # Generate middle digits
        middle_length = card_length - len(prefix) - 1  # -1 untuk checksum
        if middle_length < 0:
            middle_length = 0
        
        middle = ''.join([str(random.randint(0, 9)) for _ in range(middle_length)])
        
        # Gabungkan prefix + middle
        base_number = prefix + middle
        
        # Hitung checksum Luhn
        checksum = self.luhn_checksum(base_number)
        
        # Gabungkan untuk mendapatkan nomor kartu valid
        card_number = base_number + str(checksum)
        
        return card_number
    
    def generate_expiry_date(self, min_year_offset: int = 1, max_year_offset: int = 5) -> tuple:
        """Generate expiry date (month, year)"""
        current_year = datetime.now().year
        year = current_year + random.randint(min_year_offset, max_year_offset)
        month = random.randint(1, 12)
        
        return f"{month:02d}", str(year)
    
    def generate_cvv(self, card_type: str) -> str:
        """Generate CVV berdasarkan tipe kartu"""
        cvv_length = self.card_types.get(card_type, {}).get('cvv_length', 3)
        cvv = ''.join([str(random.randint(0, 9)) for _ in range(cvv_length)])
        return cvv
    
    def format_card_number(self, card_number: str, card_type: str) -> str:
        """Format card number sesuai tipe"""
        if card_type == 'American Express':
            # Format: 3XXX XXXXXX XXXXX
            if len(card_number) == 15:
                return f"{card_number[:4]} {card_number[4:10]} {card_number[10:]}"
        elif len(card_number) == 16:
            # Format: XXXX XXXX XXXX XXXX
            groups = [card_number[i:i+4] for i in range(0, len(card_number), 4)]
            return ' '.join(groups)
        elif len(card_number) == 13:
            # Format: XXXX XXX XXX XXX
            return f"{card_number[:4]} {card_number[4:7]} {card_number[7:10]} {card_number[10:]}"
        elif len(card_number) == 19:
            # Format: XXXX XXXX XXXX XXXX XXX
            return f"{card_number[:4]} {card_number[4:8]} {card_number[8:12]} {card_number[12:16]} {card_number[16:]}"
        
        # Default formatting (group by 4)
        groups = [card_number[i:i+4] for i in range(0, len(card_number), 4)]
        return ' '.join(groups)
    
    def generate_single_card(self, card_type: str = None, 
                           include_expiry: bool = True, 
                           include_cvv: bool = True,
                           format_type: str = 'pipe') -> Dict[str, Any]:
        """Generate single credit card dengan semua detail"""
        if not card_type or card_type == 'random':
            card_type = random.choice(list(self.card_types.keys()))
        
        # Generate card number
        card_number = self.generate_card_number(card_type)
        
        # Generate expiry date
        expiry_month, expiry_year = self.generate_expiry_date() if include_expiry else (None, None)
        
        # Generate CVV
        cvv = self.generate_cvv(card_type) if include_cvv else None
        
        # Format sesuai request
        formatted = card_number
        if format_type == 'pipe':
            # Format: 5518277840623423|08|2027|693
            if include_expiry:
                formatted += f"|{expiry_month}|{expiry_year}"
                if include_cvv:
                    formatted += f"|{cvv}"
            elif include_cvv:
                formatted += f"|||{cvv}"
        
        elif format_type == 'slash':
            # Format: 5518277840623423/08/2027/693
            if include_expiry:
                formatted += f"/{expiry_month}/{expiry_year}"
                if include_cvv:
                    formatted += f"/{cvv}"
            elif include_cvv:
                formatted += f"///{cvv}"
        
        elif format_type == 'dash':
            # Format: 5518-2778-4062-3423 08/2027 CVV:693
            formatted = self.format_card_number(card_number, card_type)
            if include_expiry:
                formatted += f" {expiry_month}/{expiry_year[-2:]}"
                if include_cvv:
                    formatted += f" CVV:{cvv}"
            elif include_cvv:
                formatted += f" CVV:{cvv}"
        
        else:  # plain
            formatted = card_number
        
        return {
            'card_type': card_type,
            'card_number': card_number,
            'formatted_number': self.format_card_number(card_number, card_type),
            'expiry_month': expiry_month,
            'expiry_year': expiry_year,
            'cvv': cvv,
            'formatted': formatted,
            'format_type': format_type,
            'length': len(card_number),
            'is_valid': True,  # Karena sudah pakai Luhn
            'generated_at': datetime.now().isoformat()
        }
    
    def generate_bulk_cards(self, count: int = 10, card_type: str = None,
                          include_expiry: bool = True, include_cvv: bool = True,
                          format_type: str = 'pipe') -> List[Dict[str, Any]]:
        """Generate multiple credit cards"""
        cards = []
        for _ in range(count):
            card = self.generate_single_card(
                card_type=card_type,
                include_expiry=include_expiry,
                include_cvv=include_cvv,
                format_type=format_type
            )
            cards.append(card)
        
        return cards
    
    def generate_test_cards(self, card_type: str = 'Visa', count: int = 5) -> List[Dict[str, Any]]:
        """Generate test cards yang sudah diketahui valid"""
        test_prefixes = {
            'Visa': ['4539', '4556', '4916', '4532', '4929', '4024', '4485', '4716'],
            'MasterCard': ['51', '52', '53', '54', '55'],
            'American Express': ['34', '37'],
            'Discover': ['6011', '65'],
            'JCB': ['35'],
        }
        
        cards = []
        prefixes = test_prefixes.get(card_type, ['4'])  # Default ke Visa
        
        for _ in range(count):
            prefix = random.choice(prefixes)
            length = random.choice(self.card_types.get(card_type, {}).get('lengths', [16]))
            
            # Generate middle digits
            middle_length = length - len(prefix) - 1
            middle = ''.join([str(random.randint(0, 9)) for _ in range(middle_length)])
            
            # Calculate checksum
            base = prefix + middle
            checksum = self.luhn_checksum(base)
            card_number = base + str(checksum)
            
            # Generate expiry (2-4 tahun dari sekarang)
            current_year = datetime.now().year
            year = current_year + random.randint(2, 4)
            month = random.randint(1, 12)
            
            # Generate CVV
            cvv_length = self.card_types.get(card_type, {}).get('cvv_length', 3)
            cvv = ''.join([str(random.randint(0, 9)) for _ in range(cvv_length)])
            
            cards.append({
                'card_type': card_type,
                'card_number': card_number,
                'formatted_number': self.format_card_number(card_number, card_type),
                'expiry_month': f"{month:02d}",
                'expiry_year': str(year),
                'cvv': cvv,
                'formatted': f"{card_number}|{month:02d}|{year}|{cvv}",
                'is_valid': True,
                'purpose': 'test'
            })
        
        return cards

# Initialize generator
cc_generator = CCGenerator()

# ==================== HELPER FUNCTIONS ====================
def parse_card_input(card_input: str) -> Dict[str, Any]:
    """Parse input tanpa batasan format"""
    result = {
        'card_number': '',
        'expiration_month': None,
        'expiration_year': None,
        'cvv': None
    }
    
    card_input = card_input.strip()
    
    # Coba semua kemungkinan format
    if '|' in card_input:
        parts = card_input.split('|')
        if len(parts) >= 1:
            result['card_number'] = parts[0].strip()
        if len(parts) >= 2:
            result['expiration_month'] = parts[1].strip()
        if len(parts) >= 3:
            result['expiration_year'] = parts[2].strip()
        if len(parts) >= 4:
            result['cvv'] = parts[3].strip()
    elif '/' in card_input:
        # Format: 5518277840623423/08/2027/693
        parts = card_input.split('/')
        if len(parts) >= 1:
            result['card_number'] = parts[0].strip()
        if len(parts) >= 2:
            result['expiration_month'] = parts[1].strip()
        if len(parts) >= 3:
            result['expiration_year'] = parts[2].strip()
        if len(parts) >= 4:
            result['cvv'] = parts[3].strip()
    else:
        # Anggap semua input adalah card number
        result['card_number'] = card_input
    
    return result

def clean_card_number(card_number: str) -> str:
    """Clean card number - accept any length"""
    return re.sub(r'[^\d]', '', card_number)

def luhn_check(card_number: str) -> Dict[str, Any]:
    """Luhn check untuk panjang berapapun"""
    if not card_number.isdigit():
        return {'is_valid': False, 'total': 0, 'remainder': 0}
    
    digits = [int(d) for d in card_number]
    total = 0
    
    for i, digit in enumerate(reversed(digits)):
        if i % 2 == 1:
            doubled = digit * 2
            if doubled >= 10:
                total += 1 + (doubled % 10)
            else:
                total += doubled
        else:
            total += digit
    
    return {
        'is_valid': total % 10 == 0,
        'total': total,
        'remainder': total % 10
    }

def identify_card_type(card_number: str) -> Dict[str, Any]:
    """Identify card type - relaxed rules"""
    CARD_TYPES = {
        'Visa': {'prefixes': ['4'], 'lengths': [13, 16, 19]},
        'MasterCard': {'prefixes': ['51', '52', '53', '54', '55', '2221-2720'], 'lengths': [16]},
        'American Express': {'prefixes': ['34', '37'], 'lengths': [15]},
        'Discover': {'prefixes': ['6011', '65'], 'lengths': [16, 19]},
        'JCB': {'prefixes': ['3528-3589'], 'lengths': [16, 19]},
        'Diners Club': {'prefixes': ['300-305', '36', '38'], 'lengths': [14, 16, 19]},
        'Maestro': {'prefixes': ['5018', '5020', '5038', '5893', '6304', '6759', '6761', '6762', '6763'], 'lengths': [12, 19]},
        'UnionPay': {'prefixes': ['62'], 'lengths': [16, 17, 18, 19]},
        'Unknown': {'prefixes': [], 'lengths': []}
    }
    
    for card_type, info in CARD_TYPES.items():
        if card_type == 'Unknown':
            continue
            
        for prefix in info['prefixes']:
            if '-' in prefix:
                start, end = map(int, prefix.split('-'))
                prefix_len = len(str(start))
                if len(card_number) >= prefix_len:
                    try:
                        card_prefix = int(card_number[:prefix_len])
                        if start <= card_prefix <= end:
                            return {'type': card_type, 'length_valid': True}
                    except:
                        pass
            elif card_number.startswith(prefix):
                return {'type': card_type, 'length_valid': True}
    
    return {'type': 'Unknown', 'length_valid': True}

def mask_card(card_input: str) -> str:
    """Mask card number for display"""
    if not card_input:
        return ""
    
    # Extract numbers
    numbers = re.findall(r'\d+', card_input)
    if numbers:
        full_number = ''.join(numbers)
        if len(full_number) >= 8:
            return f"{full_number[:4]}******{full_number[-4:]}"
        elif len(full_number) >= 4:
            return f"{full_number[:4]}****"
    return card_input[:10] + "..." if len(card_input) > 10 else card_input

def save_to_db(card_data: Dict[str, Any], source: str = 'validation'):
    """Save card data to database"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        INSERT INTO validations 
        (card_number, cleaned_number, card_type, is_valid, luhn_total, fraud_risk, 
         expiration_month, expiration_year, cvv, length, source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        card_data.get('card_input') or card_data.get('formatted', ''),
        card_data.get('cleaned_number', ''),
        card_data.get('card_type', 'Unknown'),
        card_data.get('is_valid', False),
        card_data.get('luhn_total', 0),
        card_data.get('fraud_risk', 'Low'),
        card_data.get('expiration_month'),
        card_data.get('expiration_year'),
        card_data.get('cvv'),
        card_data.get('length', 0),
        source
    ))
    
    conn.commit()
    conn.close()

# ==================== VALIDATION ENDPOINTS ====================
@app.post("/validate", response_model=ValidationResponse)
async def validate_card(request: ValidationRequest):
    """Validate card with NO restrictions"""
    
    # Parse input
    parsed_input = parse_card_input(request.card_input)
    card_number_raw = parsed_input['card_number']
    
    if not card_number_raw:
        raise HTTPException(status_code=400, detail="No input provided")
    
    # Clean card number
    cleaned_number = clean_card_number(card_number_raw)
    
    if not cleaned_number:
        raise HTTPException(status_code=400, detail="No digits found")
    
    # Terima panjang berapapun, tapi minimal 8 digit untuk Luhn meaningful
    if len(cleaned_number) < 4:
        raise HTTPException(status_code=400, detail="Too short for validation")
    
    # Luhn check (bekerja untuk panjang berapapun)
    luhn_result = luhn_check(cleaned_number)
    
    # Identify card type
    card_info = identify_card_type(cleaned_number)
    
    # Basic fraud check
    fraud_risk = "Low"
    warnings = []
    
    if len(set(cleaned_number)) == 1:
        warnings.append("All digits are identical")
        fraud_risk = "High"
    
    if cleaned_number.startswith('0'):
        warnings.append("Starts with zero")
    
    # Check for test numbers
    test_patterns = [
        ('4' * 16, "Visa test pattern"),
        ('5' * 16, "MasterCard test pattern"),
        ('3' * 15, "Amex test pattern"),
        ('6' * 16, "Discover test pattern"),
        ('1' * 16, "Test pattern"),
        ('0' * 16, "Zero pattern")
    ]
    
    for pattern, message in test_patterns:
        if cleaned_number == pattern:
            warnings.append(f"Test card detected: {message}")
            fraud_risk = "High"
            break
    
    # Format for display
    if len(cleaned_number) <= 4:
        formatted_card = cleaned_number
    elif len(cleaned_number) == 15:  # Amex
        formatted_card = f"{cleaned_number[:4]} {cleaned_number[4:10]} {cleaned_number[10:]}"
    else:
        # Group by 4, sisa di akhir
        groups = []
        for i in range(0, len(cleaned_number), 4):
            groups.append(cleaned_number[i:i+4])
        formatted_card = ' '.join(groups)
    
    # Suggestions
    suggestions = []
    if not luhn_result['is_valid']:
        suggestions.append(f"Luhn check failed. Checksum should be {(10 - luhn_result['remainder']) % 10}")
    
    if len(cleaned_number) not in [13, 15, 16, 19]:
        suggestions.append(f"Unusual length: {len(cleaned_number)} digits")
    
    # Save to DB
    save_to_db({
        'card_input': request.card_input,
        'cleaned_number': cleaned_number,
        'card_type': card_info['type'],
        'is_valid': luhn_result['is_valid'],
        'luhn_total': luhn_result['total'],
        'fraud_risk': fraud_risk,
        'expiration_month': parsed_input['expiration_month'],
        'expiration_year': parsed_input['expiration_year'],
        'cvv': parsed_input['cvv'],
        'length': len(cleaned_number)
    }, source='validation')
    
    # Mask card number
    masked_number = cleaned_number
    if len(cleaned_number) >= 8:
        masked_number = f"{cleaned_number[:4]}******{cleaned_number[-4:]}"
    
    return ValidationResponse(
        original_input=request.card_input,
        card_number=masked_number,
        cleaned_number=cleaned_number,
        card_type=card_info['type'],
        is_valid=luhn_result['is_valid'],
        luhn_total=luhn_result['total'],
        luhn_remainder=luhn_result['remainder'],
        fraud_risk=fraud_risk,
        warnings=warnings,
        suggestions=suggestions,
        formatted_card=formatted_card,
        expiration_month=parsed_input['expiration_month'],
        expiration_year=parsed_input['expiration_year'],
        cvv=parsed_input['cvv'],
        length=len(cleaned_number)
    )

@app.post("/validate/batch")
async def batch_validate(card_inputs: List[str]):
    """Batch validate unlimited cards"""
    results = []
    
    for card_input in card_inputs[:10000]:  # Batas 10,000 untuk safety
        try:
            # Reuse single validation logic
            parsed_input = parse_card_input(card_input)
            cleaned_number = clean_card_number(parsed_input['card_number'])
            
            if not cleaned_number or len(cleaned_number) < 4:
                results.append({
                    'input': card_input,
                    'is_valid': False,
                    'error': 'Invalid input',
                    'card_type': 'Unknown',
                    'length': 0,
                    'luhn_total': 0
                })
                continue
            
            luhn_result = luhn_check(cleaned_number)
            card_info = identify_card_type(cleaned_number)
            
            # Fraud check
            fraud_risk = "Low"
            if len(set(cleaned_number)) == 1:
                fraud_risk = "High"
            
            result = {
                'input': card_input,
                'cleaned': cleaned_number,
                'card_type': card_info['type'],
                'is_valid': luhn_result['is_valid'],
                'luhn_total': luhn_result['total'],
                'length': len(cleaned_number),
                'fraud_risk': fraud_risk,
                'warnings': []
            }
            
            if cleaned_number.startswith('0'):
                result['warnings'].append("Starts with zero")
            
            results.append(result)
            
            # Save to DB
            save_to_db({
                'card_input': card_input,
                'cleaned_number': cleaned_number,
                'card_type': card_info['type'],
                'is_valid': luhn_result['is_valid'],
                'luhn_total': luhn_result['total'],
                'fraud_risk': fraud_risk,
                'expiration_month': parsed_input['expiration_month'],
                'expiration_year': parsed_input['expiration_year'],
                'cvv': parsed_input['cvv'],
                'length': len(cleaned_number)
            }, source='batch_validation')
            
        except Exception as e:
            results.append({
                'input': card_input,
                'is_valid': False,
                'error': str(e)
            })
    
    return {
        'success': True,
        'total_processed': len(results),
        'valid_count': sum(1 for r in results if r.get('is_valid', False)),
        'invalid_count': sum(1 for r in results if not r.get('is_valid', True)),
        'results': results,
        'pipe_format_available': True
    }

# ==================== COPY VALID CARDS ENDPOINTS ====================
@app.get("/valid-cards")
async def get_valid_cards(limit: int = 100, format_type: str = "pipe"):
    """Get all valid cards with pipe format"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT cleaned_number, expiration_month, expiration_year, cvv, card_type, timestamp
        FROM validations 
        WHERE is_valid = 1 AND cleaned_number IS NOT NULL AND LENGTH(cleaned_number) >= 12
        ORDER BY timestamp DESC
        LIMIT ?
    ''', (limit,))
    
    valid_cards = []
    for row in cursor.fetchall():
        cleaned, exp_month, exp_year, cvv, card_type, timestamp = row
        
        if not cleaned:
            continue
        
        # Use provided data or generate defaults
        expiry_month = exp_month or str(random.randint(1, 12)).zfill(2)
        current_year = datetime.now().year
        expiry_year = exp_year or str(current_year + random.randint(1, 5))
        cvv_code = cvv or str(random.randint(100, 999))
        
        if format_type == "pipe":
            formatted = f"{cleaned}|{expiry_month}|{expiry_year}|{cvv_code}"
        elif format_type == "slash":
            formatted = f"{cleaned}/{expiry_month}/{expiry_year}/{cvv_code}"
        else:
            formatted = cleaned
        
        valid_cards.append({
            'card_number': cleaned,
            'formatted': formatted,
            'card_type': card_type,
            'expiry_month': expiry_month,
            'expiry_year': expiry_year,
            'cvv': cvv_code,
            'timestamp': timestamp,
            'masked': mask_card(cleaned)
        })
    
    conn.close()
    
    return {
        'success': True,
        'count': len(valid_cards),
        'format': format_type,
        'cards': valid_cards,
        'example_format': 'XXXX|MM|YYYY|CVV' if format_type == 'pipe' else 'XXXX/MM/YYYY/CVV',
        'example': '2266008055479012|06|2027|847' if valid_cards else None
    }

@app.get("/valid-cards/csv")
async def get_valid_cards_csv():
    """Export valid cards as CSV in pipe format"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT cleaned_number, expiration_month, expiration_year, cvv
        FROM validations 
        WHERE is_valid = 1 AND cleaned_number IS NOT NULL AND LENGTH(cleaned_number) >= 12
        ORDER BY timestamp DESC
        LIMIT 1000
    ''')
    
    csv_content = "Card Number|Expiry Month|Expiry Year|CVV\n"
    
    for row in cursor.fetchall():
        cleaned, exp_month, exp_year, cvv = row
        
        if not cleaned:
            continue
        
        expiry_month = exp_month or str(random.randint(1, 12)).zfill(2)
        current_year = datetime.now().year
        expiry_year = exp_year or str(current_year + random.randint(1, 5))
        cvv_code = cvv or str(random.randint(100, 999))
        
        csv_content += f"{cleaned}|{expiry_month}|{expiry_year}|{cvv_code}\n"
    
    conn.close()
    
    filename = f"valid_cards_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    
    return {
        'success': True,
        'filename': filename,
        'content': csv_content,
        'count': csv_content.count('\n') - 1,
        'format': 'pipe'
    }

@app.get("/valid-cards/recent")
async def get_recent_valid_cards(limit: int = 50):
    """Get recent valid cards"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT cleaned_number, card_type, timestamp, fraud_risk
        FROM validations 
        WHERE is_valid = 1 AND cleaned_number IS NOT NULL
        ORDER BY timestamp DESC
        LIMIT ?
    ''', (limit,))
    
    recent_cards = []
    for row in cursor.fetchall():
        cleaned, card_type, timestamp, fraud_risk = row
        
        if not cleaned:
            continue
        
        recent_cards.append({
            'card_number': cleaned,
            'card_type': card_type,
            'timestamp': timestamp,
            'fraud_risk': fraud_risk,
            'masked': mask_card(cleaned),
            'pipe_format': f"{cleaned}|01|2027|123"  # Default format
        })
    
    conn.close()
    
    return {
        'success': True,
        'count': len(recent_cards),
        'cards': recent_cards
    }

# ==================== GENERATOR ENDPOINTS ====================
@app.post("/generate/single")
async def generate_single_card(request: GenerateRequest):
    """Generate single credit card"""
    try:
        card = cc_generator.generate_single_card(
            card_type=request.card_type,
            include_expiry=request.include_expiry,
            include_cvv=request.include_cvv,
            format_type=request.format_type
        )
        
        # Validasi otomatis jika diminta
        validation_result = None
        if request.validate_after_generate:
            try:
                validation_result = await validate_card(ValidationRequest(
                    card_input=card['formatted'],
                    check_fraud=True
                ))
                card['validation_result'] = validation_result.dict()
            except Exception as e:
                card['validation_result'] = {'error': str(e)}
        
        # Save generated card to DB
        save_to_db({
            'card_input': card['formatted'],
            'cleaned_number': card['card_number'],
            'card_type': card['card_type'],
            'is_valid': True,
            'luhn_total': 0,  # Will be calculated in validation
            'fraud_risk': 'Low',
            'expiration_month': card['expiry_month'],
            'expiration_year': card['expiry_year'],
            'cvv': card['cvv'],
            'length': card['length']
        }, source='generator')
        
        return {
            "success": True,
            "message": "Card generated successfully",
            "card": card,
            "validation": validation_result.dict() if validation_result else None,
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Generation failed: {str(e)}")

@app.post("/generate/bulk")
async def generate_bulk_cards(request: GenerateRequest):
    """Generate multiple cards of same type"""
    try:
        cards = cc_generator.generate_bulk_cards(
            count=request.count,
            card_type=request.card_type,
            include_expiry=request.include_expiry,
            include_cvv=request.include_cvv,
            format_type=request.format_type
        )
        
        # Validasi batch jika diminta
        validation_results = []
        if request.validate_after_generate:
            for card in cards:
                try:
                    validation = await validate_card(ValidationRequest(
                        card_input=card['formatted'],
                        check_fraud=True
                    ))
                    validation_results.append(validation.dict())
                except Exception as e:
                    validation_results.append({"error": str(e)})
            
            for i, card in enumerate(cards):
                card['validation_result'] = validation_results[i] if i < len(validation_results) else {}
        
        # Save all generated cards to DB
        for card in cards:
            save_to_db({
                'card_input': card['formatted'],
                'cleaned_number': card['card_number'],
                'card_type': card['card_type'],
                'is_valid': True,
                'luhn_total': 0,
                'fraud_risk': 'Low',
                'expiration_month': card['expiry_month'],
                'expiration_year': card['expiry_year'],
                'cvv': card['cvv'],
                'length': card['length']
            }, source='generator')
        
        return {
            "success": True,
            "message": f"Successfully generated {len(cards)} cards",
            "count": len(cards),
            "card_type": request.card_type or "Random",
            "cards": cards,
            "validations": validation_results if request.validate_after_generate else None,
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Bulk generation failed: {str(e)}")

@app.post("/generate/mixed")
async def generate_mixed_cards(request: BulkGenerateRequest):
    """Generate mixed cards by type distribution"""
    try:
        all_cards = []
        
        for card_type, count in request.counts_by_type.items():
            if count > 0:
                cards = cc_generator.generate_bulk_cards(
                    count=count,
                    card_type=card_type,
                    include_expiry=request.include_expiry,
                    include_cvv=request.include_cvv,
                    format_type=request.format_type
                )
                all_cards.extend(cards)
        
        # Shuffle cards
        random.shuffle(all_cards)
        
        # Save all generated cards to DB
        for card in all_cards:
            save_to_db({
                'card_input': card['formatted'],
                'cleaned_number': card['card_number'],
                'card_type': card['card_type'],
                'is_valid': True,
                'luhn_total': 0,
                'fraud_risk': 'Low',
                'expiration_month': card['expiry_month'],
                'expiration_year': card['expiry_year'],
                'cvv': card['cvv'],
                'length': card['length']
            }, source='generator')
        
        return {
            "success": True,
            "message": f"Successfully generated {len(all_cards)} mixed cards",
            "total_count": len(all_cards),
            "distribution": request.counts_by_type,
            "cards": all_cards,
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Mixed generation failed: {str(e)}")

@app.get("/generate/test-cards")
async def get_test_cards(card_type: str = "Visa", count: int = 5):
    """Get pre-defined test cards"""
    try:
        cards = cc_generator.generate_test_cards(card_type=card_type, count=count)
        
        # Save test cards to DB
        for card in cards:
            save_to_db({
                'card_input': card['formatted'],
                'cleaned_number': card['card_number'],
                'card_type': card['card_type'],
                'is_valid': True,
                'luhn_total': 0,
                'fraud_risk': 'Low',
                'expiration_month': card['expiry_month'],
                'expiration_year': card['expiry_year'],
                'cvv': card['cvv'],
                'length': len(card['card_number'])
            }, source='test_generator')
        
        return {
            "success": True,
            "message": f"Generated {len(cards)} test cards",
            "card_type": card_type,
            "count": len(cards),
            "cards": cards,
            "note": "These are valid test cards with correct Luhn checksum",
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Test cards generation failed: {str(e)}")

@app.get("/generate/types")
async def get_card_types():
    """Get available card types for generation"""
    types_info = {}
    
    for card_type, info in cc_generator.card_types.items():
        types_info[card_type] = {
            "prefixes": info['prefixes'],
            "lengths": info['lengths'],
            "cvv_length": info['cvv_length'],
            "example_format": info['formats'][0] if info['formats'] else "XXXX-XXXX-XXXX-XXXX",
            "description": get_card_type_description(card_type)
        }
    
    return {
        "success": True,
        "available_types": list(cc_generator.card_types.keys()),
        "total_types": len(cc_generator.card_types),
        "types_info": types_info,
        "recommended": {
            "most_popular": ["Visa", "MasterCard"],
            "international": ["American Express", "Discover", "JCB"],
            "regional": ["Diners Club", "Maestro", "UnionPay"]
        }
    }

def get_card_type_description(card_type: str) -> str:
    """Get description for card type"""
    descriptions = {
        'Visa': 'Most widely accepted credit card worldwide',
        'MasterCard': 'Second most widely accepted credit card',
        'American Express': 'Premium charge card with membership rewards',
        'Discover': 'Popular in the United States with cashback rewards',
        'JCB': 'Japanese credit card company, popular in Asia',
        'Diners Club': 'First credit card, now owned by Discover',
        'Maestro': 'Debit card service owned by MasterCard',
        'UnionPay': 'Chinese banking card, largest card issuer in the world',
        'Unknown': 'Generic or unknown card type'
    }
    return descriptions.get(card_type, 'Unknown card type')

@app.get("/generate/format-examples")
async def get_format_examples():
    """Get examples of different output formats"""
    card = cc_generator.generate_single_card(card_type="MasterCard")
    
    examples = {
        "pipe": f"{card['card_number']}|{card['expiry_month']}|{card['expiry_year']}|{card['cvv']}",
        "slash": f"{card['card_number']}/{card['expiry_month']}/{card['expiry_year']}/{card['cvv']}",
        "dash": f"{card['formatted_number']} {card['expiry_month']}/{card['expiry_year'][-2:]} CVV:{card['cvv']}",
        "plain": card['card_number'],
        "json": json.dumps({
            "card_number": card['card_number'],
            "expiry": f"{card['expiry_month']}/{card['expiry_year']}",
            "cvv": card['cvv'],
            "type": card['card_type']
        }, indent=2)
    }
    
    recommendations = {
        "pipe": "Best for batch processing and database storage",
        "slash": "Alternative separator, easily parsed",
        "dash": "Human readable format for display",
        "plain": "Card number only, for simple validation",
        "json": "Full metadata, best for API responses"
    }
    
    return {
        "success": True,
        "formats": {
            "pipe": "XXXX|MM|YYYY|CVV (Recommended for batch)",
            "slash": "XXXX/MM/YYYY/CVV",
            "dash": "XXXX XXXX XXXX XXXX MM/YY CVV:XXX",
            "plain": "XXXXXXXXXXXXXXXX (card number only)",
            "json": "Full JSON object with metadata"
        },
        "examples": examples,
        "recommendations": recommendations,
        "current_card": {
            "type": card['card_type'],
            "number": mask_card(card['card_number']),
            "length": card['length']
        }
    }

@app.get("/generate/stats")
async def get_generation_stats():
    """Get statistics about generated cards"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    # Total generated cards
    cursor.execute('SELECT COUNT(*) FROM validations WHERE source LIKE "%generator%"')
    total_generated = cursor.fetchone()[0]
    
    # By card type
    cursor.execute('''
        SELECT card_type, COUNT(*) as count 
        FROM validations 
        WHERE source LIKE "%generator%"
        GROUP BY card_type 
        ORDER BY count DESC
    ''')
    by_type = {row[0]: row[1] for row in cursor.fetchall()}
    
    # By date
    cursor.execute('''
        SELECT DATE(timestamp) as date, COUNT(*) as count 
        FROM validations 
        WHERE source LIKE "%generator%"
        GROUP BY DATE(timestamp) 
        ORDER BY date DESC 
        LIMIT 7
    ''')
    last_7_days = [{'date': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    # Most generated formats
    cursor.execute('''
        SELECT SUBSTR(card_number, 1, 4) as prefix, COUNT(*) as count
        FROM validations 
        WHERE source LIKE "%generator%" AND LENGTH(cleaned_number) >= 4
        GROUP BY SUBSTR(cleaned_number, 1, 4)
        ORDER BY count DESC
        LIMIT 10
    ''')
    top_prefixes = [{'prefix': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    conn.close()
    
    return {
        "success": True,
        "stats": {
            "total_generated": total_generated,
            "by_card_type": by_type,
            "last_7_days": last_7_days,
            "top_prefixes": top_prefixes
        },
        "summary": f"Total cards generated: {total_generated}"
    }

# ==================== DATA ENDPOINTS ====================
@app.get("/stats")
async def get_stats():
    """Get unlimited stats"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM validations')
    total = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE is_valid = 1')
    valid = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE source LIKE "%generator%"')
    generated = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE source LIKE "%validation%"')
    validated = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT card_type, COUNT(*) as count 
        FROM validations 
        GROUP BY card_type 
        ORDER BY count DESC
        LIMIT 10
    ''')
    by_type = {row[0]: row[1] for row in cursor.fetchall()}
    
    cursor.execute('''
        SELECT fraud_risk, COUNT(*) as count 
        FROM validations 
        GROUP BY fraud_risk 
        ORDER BY count DESC
    ''')
    by_fraud = {row[0]: row[1] for row in cursor.fetchall()}
    
    cursor.execute('''
        SELECT AVG(length) FROM validations WHERE length > 0
    ''')
    avg_length = cursor.fetchone()[0]
    
    conn.close()
    
    return {
        "success": True,
        "stats": {
            "total_validations": total,
            "valid_cards": valid,
            "invalid_cards": total - valid,
            "generated_cards": generated,
            "validated_cards": validated,
            "validity_rate": round((valid / total * 100), 2) if total > 0 else 0,
            "top_card_types": by_type,
            "fraud_distribution": by_fraud,
            "average_length": round(avg_length, 2) if avg_length else 0,
        },
        "last_updated": datetime.now().isoformat()
    }

@app.get("/stats/detailed")
async def get_detailed_stats():
    """Get detailed statistics"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM validations')
    total = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE is_valid = 1')
    valid = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE is_valid = 0')
    invalid = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM validations WHERE source LIKE "%generator%"')
    generated = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT card_type, COUNT(*) as count 
        FROM validations 
        GROUP BY card_type 
        ORDER BY count DESC
    ''')
    by_type = [{'type': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT fraud_risk, COUNT(*) as count 
        FROM validations 
        GROUP BY fraud_risk 
        ORDER BY count DESC
    ''')
    by_fraud_risk = [{'risk': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT DATE(timestamp) as date, COUNT(*) as count 
        FROM validations 
        GROUP BY DATE(timestamp) 
        ORDER BY date DESC 
        LIMIT 30
    ''')
    daily_counts = [{'date': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT cleaned_number, COUNT(*) as duplicates 
        FROM validations 
        GROUP BY cleaned_number 
        HAVING COUNT(*) > 1 
        ORDER BY duplicates DESC 
        LIMIT 20
    ''')
    duplicates = [{'number': mask_card(row[0]), 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT length, COUNT(*) as count 
        FROM validations 
        WHERE length > 0 
        GROUP BY length 
        ORDER BY count DESC
        LIMIT 10
    ''')
    common_lengths = [{'length': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT strftime('%H', timestamp) as hour, COUNT(*) as count 
        FROM validations 
        GROUP BY hour 
        ORDER BY hour
    ''')
    hourly_activity = [{'hour': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    cursor.execute('''
        SELECT source, COUNT(*) as count 
        FROM validations 
        GROUP BY source 
        ORDER BY count DESC
    ''')
    by_source = [{'source': row[0], 'count': row[1]} for row in cursor.fetchall()]
    
    conn.close()
    
    return {
        "success": True,
        "summary": {
            "total": total,
            "valid": valid,
            "invalid": invalid,
            "generated": generated,
            "validity_rate": round((valid / total * 100), 2) if total > 0 else 0,
            "invalidity_rate": round((invalid / total * 100), 2) if total > 0 else 0,
            "generation_rate": round((generated / total * 100), 2) if total > 0 else 0
        },
        "by_card_type": by_type,
        "by_fraud_risk": by_fraud_risk,
        "by_source": by_source,
        "daily_counts": daily_counts,
        "hourly_activity": hourly_activity,
        "duplicate_cards": duplicates,
        "common_lengths": common_lengths,
        "last_updated": datetime.now().isoformat()
    }

@app.get("/recent")
async def get_recent(limit: int = 10000, source: str = None):
    """Get recent validations - parameter limit"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    query = '''
        SELECT id, timestamp, card_number, card_type, is_valid, luhn_total, fraud_risk, length, source 
        FROM validations 
        WHERE 1=1
    '''
    params = []
    
    if source:
        query += ' AND source = ?'
        params.append(source)
    
    query += ' ORDER BY timestamp DESC'
    
    if limit > 0:
        query += ' LIMIT ?'
        params.append(limit)
    
    cursor.execute(query, params)
    
    recent = [
        {
            'id': row[0],
            'timestamp': row[1],
            'card_masked': mask_card(row[2]),
            'card_type': row[3],
            'is_valid': bool(row[4]),
            'luhn_total': row[5],
            'fraud_risk': row[6],
            'length': row[7],
            'source': row[8]
        }
        for row in cursor.fetchall()
    ]
    
    conn.close()
    return {
        "success": True,
        "total": len(recent),
        "recent_validations": recent,
        "showing_all": limit <= 0,
        "source_filter": source
    }

@app.get("/all")
async def get_all_validations():
    """Get ALL validations from database"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT id, timestamp, card_number, cleaned_number, card_type, 
               is_valid, luhn_total, fraud_risk, expiration_month, 
               expiration_year, cvv, length, source
        FROM validations 
        ORDER BY timestamp DESC
    ''')
    
    columns = [description[0] for description in cursor.description]
    all_data = []
    
    for row in cursor.fetchall():
        item = dict(zip(columns, row))
        # Mask sensitive data
        item['card_masked'] = mask_card(item['card_number'])
        # Clean up values
        if item['cvv']:
            item['cvv_masked'] = '***'
        if item['expiration_year']:
            item['expiration_year_short'] = str(item['expiration_year'])[-2:]
        all_data.append(item)
    
    conn.close()
    
    return {
        "success": True,
        "total": len(all_data),
        "validations": all_data,
        "last_updated": datetime.now().isoformat()
    }

@app.get("/export/csv")
async def export_to_csv():
    """Export all data to CSV format"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT timestamp, card_type, is_valid, luhn_total, fraud_risk, 
               expiration_month, expiration_year, length, cleaned_number, source
        FROM validations 
        ORDER BY timestamp DESC
    ''')
    
    # Prepare CSV content
    csv_content = "Timestamp,Card Type,Status,Luhn Total,Fraud Risk,Exp Month,Exp Year,Length,Cleaned Number (First 4),Source\n"
    
    for row in cursor.fetchall():
        timestamp, card_type, is_valid, luhn_total, fraud_risk, exp_month, exp_year, length, cleaned, source = row
        status = "VALID" if is_valid else "INVALID"
        cleaned_display = cleaned[:4] + "****" if cleaned and len(cleaned) >= 4 else "N/A"
        csv_content += f'"{timestamp}","{card_type}","{status}",{luhn_total},"{fraud_risk}","{exp_month or ""}","{exp_year or ""}",{length},"{cleaned_display}","{source}"\n'
    
    conn.close()
    
    filename = f'card_validations_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
    
    return {
        "success": True,
        "filename": filename,
        "csv_content": csv_content,
        "total_records": csv_content.count('\n') - 1,  # Subtract header
        "download_url": f"/download/{filename}"
    }

@app.get("/search/{query}")
async def search_validations(query: str):
    """Search validations by card number, type, or status"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    search_query = f"%{query}%"
    
    cursor.execute('''
        SELECT id, timestamp, card_number, card_type, is_valid, luhn_total, fraud_risk, length, source
        FROM validations 
        WHERE card_number LIKE ? 
           OR cleaned_number LIKE ?
           OR card_type LIKE ?
           OR fraud_risk LIKE ?
           OR source LIKE ?
        ORDER BY timestamp DESC
        LIMIT 100
    ''', (search_query, search_query, search_query, search_query, search_query))
    
    results = [
        {
            'id': row[0],
            'timestamp': row[1],
            'card_masked': mask_card(row[2]),
            'card_type': row[3],
            'is_valid': bool(row[4]),
            'luhn_total': row[5],
            'fraud_risk': row[6],
            'length': row[7],
            'source': row[8]
        }
        for row in cursor.fetchall()
    ]
    
    conn.close()
    
    return {
        "success": True,
        "query": query,
        "total_found": len(results),
        "results": results
    }

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    conn = sqlite3.connect('card_validations.db')
    cursor = conn.cursor()
    
    try:
        cursor.execute('SELECT COUNT(*) FROM validations')
        total = cursor.fetchone()[0]
        
        # Check generator
        cursor.execute('SELECT COUNT(*) FROM validations WHERE source LIKE "%generator%"')
        generated = cursor.fetchone()[0]
        
        # Check valid cards
        cursor.execute('SELECT COUNT(*) FROM validations WHERE is_valid = 1')
        valid = cursor.fetchone()[0]
        
        return {
            'status': 'healthy',
            'database': 'connected',
            'total_records': total,
            'valid_cards': valid,
            'generated_cards': generated,
            'timestamp': datetime.now().isoformat(),
            'services': {
                'validation': 'operational',
                'generation': 'operational',
                'database': 'operational',
                'api': 'operational'
            }
        }
    except Exception as e:
        return {
            'status': 'unhealthy',
            'error': str(e),
            'timestamp': datetime.now().isoformat()
        }
    finally:
        conn.close()

@app.get("/")
async def root():
    """Root endpoint with API info"""
    return {
        "message": "Credit Card Validator & Generator API",
        "version": "7.0",
        "status": "operational",
        "features": [
            "Unlimited card validation",
            "Batch validation (up to 10,000 cards)",
            "Card generation (all major types)",
            "Copy valid cards in pipe format",
            "Luhn algorithm validation",
            "Fraud detection",
            "Database storage",
            "CSV export",
            "Real-time statistics",
            "RESTful API"
        ],
        "endpoints": {
            "validation": {
                "single": "/validate (POST)",
                "batch": "/validate/batch (POST)"
            },
            "copy": {
                "valid_cards": "/valid-cards (GET)",
                "valid_cards_csv": "/valid-cards/csv (GET)",
                "recent_valid": "/valid-cards/recent (GET)"
            },
            "generation": {
                "single": "/generate/single (POST)",
                "bulk": "/generate/bulk (POST)",
                "mixed": "/generate/mixed (POST)",
                "test": "/generate/test-cards (GET)",
                "types": "/generate/types (GET)",
                "formats": "/generate/format-examples (GET)",
                "stats": "/generate/stats (GET)"
            },
            "data": {
                "stats": "/stats (GET)",
                "detailed": "/stats/detailed (GET)",
                "recent": "/recent (GET)",
                "all": "/all (GET)",
                "search": "/search/{query} (GET)",
                "export": "/export/csv (GET)"
            },
            "system": {
                "health": "/health (GET)",
                "root": "/ (GET)"
            }
        },
        "copy_format": "XXXX|MM|YYYY|CVV",
        "example": "2266008055479012|06|2027|847"
    }

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)