# Test Suite

This directory contains tests for the Abwaab API.

## Test Structure

- `test_security.py` - Authentication and authorization tests
- `test_error_handling.py` - Error handling and safe error message tests
- `test_endpoints.py` - Basic endpoint functionality tests
- `conftest.py` - Pytest configuration and fixtures

## Running Tests

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Run All Tests

```bash
pytest
```

### Run Specific Test Files

```bash
pytest tests/test_security.py
pytest tests/test_error_handling.py
pytest tests/test_endpoints.py
```

### Run with Coverage

```bash
pytest --cov=app --cov-report=html
```

### Run with Verbose Output

```bash
pytest -v
```

## Test Configuration

Tests use environment variables from `.env` file. For testing, you can:

1. Use a separate test database by setting `TEST_DATABASE_URL`
2. Use a test API key by setting `API_KEY` in your `.env` file

## Writing New Tests

When adding new tests:

1. Follow the naming convention: `test_*.py` for test files, `test_*` for test functions
2. Use fixtures from `conftest.py` (e.g., `client`, `auth_headers`)
3. Test both success and failure cases
4. Test authentication requirements for write endpoints
5. Test error handling and validation

## Test Coverage Goals

- ✅ Authentication on all write endpoints
- ✅ Error handling with safe error messages
- ✅ Input validation
- ⚠️ Integration tests with real database (requires test DB setup)
- ⚠️ End-to-end tests (requires full environment setup)

