SHELL := C:/Program Files/Git/usr/bin/bash.exe

.PHONY: all backend frontend stop

all: stop backend frontend

backend:
	cd backend && python -m uvicorn main:app --port 8000 &

frontend:
	cd frontend && npm start &

stop:
	@for port in 8000 8080; do \
		for pid in $$(netstat -ano | grep LISTENING | grep ":$$port " | awk '{print $$5}' | sort -u); do \
			echo "killing pid $$pid on port $$port"; \
			taskkill //PID $$pid //F; \
		done; \
	done
