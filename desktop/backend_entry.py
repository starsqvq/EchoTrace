import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from echotrace.desktop_server import main
    main()
